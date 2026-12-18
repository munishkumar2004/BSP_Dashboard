import logging
import os
import threading
from io import BytesIO

import pandas as pd
from PIL import Image
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.mail import EmailMessage
from django.db import close_old_connections, connection
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import content_disposition_header
from django.utils.text import get_valid_filename

from .models import AudioDataset, Dataset, ImageDataset, VideoDataset
from analytics.ai_summary import generate_ai_summary
from analytics.analyzer import DataAnalyzer
from analytics.audio_analyzer import AudioAnalyzer
from analytics.cleaner import DataCleaner
from analytics.image_analyzer import ImageAnalyzer
from analytics.pdf import generate_pdf
from analytics.security_checker import SecurityChecker
from analytics.video_analyzer import VideoAnalyzer
from ml_engine.trainer import ModelTrainer

logger = logging.getLogger(__name__)

security_checker = SecurityChecker()

MEDIA_UPLOAD_MAX_BYTES = 50 * 1024 * 1024
MEDIA_STATUS_TIMEOUT = 3600
MAX_MERGE_DATASETS = 10


# ============================================================
# Helpers
# ============================================================

def _owned_queryset(model, user):
    """Allow owner's objects and legacy objects with user=NULL; staff see all."""
    if getattr(user, 'is_staff', False):
        return model.objects.all()
    return model.objects.filter(Q(user=user) | Q(user__isnull=True))


def _get_owned_or_404(model, user, **kwargs):
    return get_object_or_404(_owned_queryset(model, user), **kwargs)


def _make_json_safe(value):
    """Convert numpy / non-JSON types to plain Python for session storage."""
    if isinstance(value, dict):
        return {str(k): _make_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_make_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, 'item'):
        try:
            return value.item()
        except Exception:
            return str(value)
    return str(value)


def _read_tabular_file(path):
    if str(path).lower().endswith('.csv'):
        try:
            return pd.read_csv(path, on_bad_lines='skip')
        except UnicodeDecodeError:
            return pd.read_csv(path, on_bad_lines='skip', encoding='latin-1')
    return pd.read_excel(path)


def _safe_pdf_filename(dataset_name):
    base = os.path.basename(dataset_name or 'dataset')
    base = get_valid_filename(base) or 'dataset'
    return f"report_{base}.pdf"


# ============================================================
# Background task
# ============================================================

def process_media_task(media_type, instance, analyzer_class, file_path):
    skip_close = getattr(settings, 'TESTING', False) or connection.in_atomic_block
    if not skip_close:
        close_old_connections()

    try:
        # Step 1: Security Check (fail-closed if checker itself crashes)
        is_safe, reason = True, "Safe"
        try:
            if media_type == 'image':
                is_safe, reason = security_checker.check_image_safety(file_path)
            elif media_type == 'audio':
                is_safe, reason = security_checker.check_audio_safety(file_path)
            elif media_type == 'video':
                is_safe, reason = security_checker.check_video_safety(file_path)
        except Exception:
            logger.exception(
                "Security check raised for %s id=%s", media_type, instance.id
            )
            is_safe, reason = False, "Security verification failed."

        # Step 2: Reject AI-generated / NSFW
        if not is_safe:
            cache.set(
                f'{media_type}_status_{instance.id}',
                f'failed: {reason}',
                timeout=MEDIA_STATUS_TIMEOUT,
            )
            try:
                if file_path and os.path.exists(file_path):
                    os.remove(file_path)
            except OSError:
                logger.exception("Failed to remove rejected file: %s", file_path)
            try:
                instance.delete()
            except Exception:
                logger.exception(
                    "Failed to delete rejected %s instance id=%s",
                    media_type, instance.id,
                )
            return

        # Step 3: Analyze real media
        cache.set(
            f'{media_type}_status_{instance.id}',
            'processing',
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        analyzer = analyzer_class(file_path)
        analysis = analyzer.get_analysis()

        cache.set(
            f'{media_type}_result_{instance.id}',
            analysis,
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        cache.set(
            f'{media_type}_status_{instance.id}',
            'completed',
            timeout=MEDIA_STATUS_TIMEOUT,
        )

    except Exception:
        logger.exception(
            "Media processing failed for %s id=%s", media_type, instance.id
        )
        cache.set(
            f'{media_type}_status_{instance.id}',
            'failed: Analysis failed.',
            timeout=MEDIA_STATUS_TIMEOUT,
        )
    finally:
        if not skip_close:
            close_old_connections()


# ============================================================
# Tabular dataset views
# ============================================================

@login_required(login_url='login')
def dataset_list_view(request):
    datasets = _owned_queryset(Dataset, request.user).order_by('-uploaded_at')
    return render(request, 'core/dataset_list.html', {'datasets': datasets})


@login_required(login_url='login')
def dashboard_view(request, dataset_id=None):
    context = {
        'image_count': _owned_queryset(ImageDataset, request.user).count(),
        'audio_count': _owned_queryset(AudioDataset, request.user).count(),
        'video_count': _owned_queryset(VideoDataset, request.user).count(),
    }
    if not dataset_id:
        return render(request, 'core/upload.html', context)

    latest_dataset = _get_owned_or_404(Dataset, request.user, id=dataset_id)

    try:
        analyzer = DataAnalyzer(latest_dataset.file.path)
        context['summary'] = analyzer.get_summary()
        context['head'] = analyzer.get_head()
        context['columns'] = analyzer.get_columns()
        context['dataset_name'] = latest_dataset.name
        context['dataset_id'] = latest_dataset.id
        context['chart'] = analyzer.get_chart()
        context['time_chart'] = analyzer.get_time_series_chart()
        context['correlation_chart'] = analyzer.get_correlation_heatmap()
        context['quality'] = analyzer.get_data_quality()
        context['text_analysis'] = analyzer.get_text_analysis()
        context['spotify_chart'] = analyzer.get_popularity_vs_danceability_chart()

        use_cache = not getattr(settings, 'TESTING', False)
        cache_key = f'ai_summary_dataset_{latest_dataset.id}'
        ai_summary = cache.get(cache_key) if use_cache else None
        if ai_summary is None:
            ai_summary = generate_ai_summary(analyzer)
            if use_cache:
                cache.set(cache_key, ai_summary, timeout=1800)
        context['ai_summary'] = ai_summary

    except Exception:
        logger.exception(
            "Dashboard analysis failed for dataset id=%s", latest_dataset.id
        )
        context['error'] = (
            "Unable to analyze this dataset. Please check the uploaded file."
        )

    return render(request, 'core/dashboard.html', context)


@login_required(login_url='login')
def upload_dataset(request):
    if request.method == 'POST' and request.FILES.get('dataset_file'):
        uploaded_file = request.FILES['dataset_file']

        if not uploaded_file.name.lower().endswith(('.csv', '.xlsx', '.xls')):
            messages.error(
                request,
                "Invalid file type! Please upload CSV or Excel file only.",
            )
            return redirect('dashboard')

        if uploaded_file.size > MEDIA_UPLOAD_MAX_BYTES:
            messages.error(
                request, "File too large! Maximum allowed size is 50MB."
            )
            return redirect('dashboard')

        try:
            dataset = Dataset(name=uploaded_file.name, file=uploaded_file)
            if request.user.is_authenticated:
                dataset.user = request.user
            dataset.save()
            messages.success(
                request,
                "Dataset uploaded successfully! Analysis is ready.",
            )
            return redirect('dashboard_with_id', dataset_id=dataset.id)
        except Exception:
            logger.exception("Dataset upload failed")
            messages.error(request, "Upload failed. Please try again.")
            return redirect('dashboard')

    return redirect('dashboard')


@login_required(login_url='login')
def train_model_view(request, dataset_id):
    latest_dataset = _get_owned_or_404(Dataset, request.user, id=dataset_id)

    if request.method != 'POST':
        messages.error(request, "Training requires a POST request.")
        return redirect('dashboard_with_id', dataset_id=dataset_id)

    target_col = request.POST.get('target_column')

    try:
        trainer = ModelTrainer(latest_dataset.file.path)
        result, error = trainer.train(target_col=target_col)
    except Exception:
        logger.exception(
            "Model training crashed for dataset id=%s", latest_dataset.id
        )
        messages.error(request, "Training failed due to an internal error.")
        return redirect('dashboard_with_id', dataset_id=dataset_id)

    if error:
        messages.error(request, f"Training failed: {error}")
        return redirect('dashboard_with_id', dataset_id=dataset_id)

    algorithm = result.get('best_algorithm', 'Unknown')
    messages.success(
        request, f"Model trained successfully using {algorithm}!"
    )
    request.session['ml_result'] = _make_json_safe(result)
    return redirect('dashboard_with_id', dataset_id=dataset_id)


@login_required(login_url='login')
def download_report_view(request, dataset_id):
    latest_dataset = _get_owned_or_404(Dataset, request.user, id=dataset_id)

    try:
        analyzer = DataAnalyzer(latest_dataset.file.path)
        ml_result = request.session.get('ml_result') or {}
        if not isinstance(ml_result, dict):
            ml_result = {}
        context = {
            'dataset_name': latest_dataset.name,
            'columns': analyzer.get_columns(),
            'head': analyzer.get_pdf_table(),
            'ml_score': ml_result.get('best_score', 'Not Trained Yet'),
            'best_algorithm': ml_result.get(
                'best_algorithm', 'Not Trained Yet'
            ),
        }
        pdf = generate_pdf(context)
    except Exception:
        logger.exception(
            "Report generation failed for dataset id=%s", latest_dataset.id
        )
        messages.error(request, "Report generation failed. Please try again.")
        return redirect('dashboard_with_id', dataset_id=dataset_id)

    if not pdf:
        messages.error(request, "Report generation failed. Please try again.")
        return redirect('dashboard_with_id', dataset_id=dataset_id)

    response = HttpResponse(pdf, content_type='application/pdf')
    filename = _safe_pdf_filename(latest_dataset.name)
    response['Content-Disposition'] = content_disposition_header(True, filename)
    return response


@login_required(login_url='login')
def email_report_view(request, dataset_id):
    latest_dataset = _get_owned_or_404(Dataset, request.user, id=dataset_id)

    try:
        analyzer = DataAnalyzer(latest_dataset.file.path)
        ml_result = request.session.get('ml_result') or {}
        if not isinstance(ml_result, dict):
            ml_result = {}
        context = {
            'dataset_name': latest_dataset.name,
            'columns': analyzer.get_columns(),
            'head': analyzer.get_pdf_table(),
            'ml_score': ml_result.get('best_score', 'Not Trained Yet'),
            'best_algorithm': ml_result.get(
                'best_algorithm', 'Not Trained Yet'
            ),
        }
        pdf = generate_pdf(context)
    except Exception:
        logger.exception(
            "Email report generation failed for dataset id=%s",
            latest_dataset.id,
        )
        messages.error(request, "Report generation failed. Please try again.")
        return redirect('dashboard_with_id', dataset_id=dataset_id)

    if not pdf:
        messages.error(request, "Report generation failed. Please try again.")
        return redirect('dashboard_with_id', dataset_id=dataset_id)

    safe_name = (latest_dataset.name or 'dataset').replace('\n', ' ').replace('\r', ' ')
    subject = f"BSP Dashboard Report: {safe_name}"
    body = (
        f"Hello,\n\nPlease find attached the analysis report for "
        f"{safe_name}.\n\nRegards,\nBSP Dashboard Team"
    )
    to_email = request.user.email or 'test@example.com'
    filename = _safe_pdf_filename(latest_dataset.name)

    try:
        email = EmailMessage(
            subject, body, settings.DEFAULT_FROM_EMAIL, [to_email]
        )
        email.attach(filename, pdf, 'application/pdf')
        email.send()
        messages.success(request, "Email sent successfully! Check terminal.")
    except Exception:
        logger.exception("Email sending failed for dataset id=%s", latest_dataset.id)
        messages.error(
            request, "Email could not be sent. Please try again later."
        )

    return redirect('dashboard_with_id', dataset_id=dataset_id)


@login_required(login_url='login')
def merge_datasets_view(request):
    datasets = _owned_queryset(Dataset, request.user).order_by('-uploaded_at')

    if request.method == 'POST':
        selected_ids = [
            sid for sid in request.POST.getlist('selected_datasets') if sid
        ]
        selected_ids = list(dict.fromkeys(selected_ids))

        if len(selected_ids) < 2:
            messages.warning(
                request, "Please select at least 2 datasets to merge."
            )
            return redirect('merge_datasets')

        if len(selected_ids) > MAX_MERGE_DATASETS:
            messages.warning(
                request,
                f"Too many datasets selected. Maximum is {MAX_MERGE_DATASETS}.",
            )
            return redirect('merge_datasets')

        try:
            dataset_map = {
                str(d.id): d
                for d in _owned_queryset(Dataset, request.user).filter(
                    id__in=selected_ids
                )
            }
            if len(dataset_map) != len(set(selected_ids)):
                messages.error(
                    request,
                    "One or more selected datasets were not found or not accessible.",
                )
                return redirect('merge_datasets')

            dfs = [
                _read_tabular_file(dataset_map[sid].file.path)
                for sid in selected_ids
            ]
            merged_df = pd.concat(dfs, ignore_index=True)

            csv_buffer = BytesIO()
            merged_df.to_csv(csv_buffer, index=False)
            csv_buffer.seek(0)

            filename = f"merged_{len(selected_ids)}files.csv"
            new_dataset = Dataset(name=filename)
            if request.user.is_authenticated:
                new_dataset.user = request.user
            new_dataset.file.save(
                filename, ContentFile(csv_buffer.read()), save=False
            )
            new_dataset.save()

            messages.success(request, "Datasets merged successfully!")
            return redirect('dashboard_with_id', dataset_id=new_dataset.id)

        except Exception:
            logger.exception("Dataset merge failed")
            messages.error(request, "Merge failed. Please try again.")
            return redirect('merge_datasets')

    return render(
        request, 'core/merge_datasets.html', {'datasets': datasets}
    )


@login_required(login_url='login')
def clean_data_view(request, dataset_id):
    latest_dataset = _get_owned_or_404(Dataset, request.user, id=dataset_id)

    if request.method == 'POST':
        try:
            cleaner = DataCleaner(latest_dataset.file.path)
            if request.POST.get('remove_duplicates'):
                cleaner.remove_duplicates()
            if request.POST.get('fill_numeric'):
                cleaner.fill_numeric_missing()
            if request.POST.get('fill_text'):
                cleaner.fill_text_missing()
            if request.POST.get('drop_missing'):
                cleaner.drop_missing_rows()

            csv_buffer = BytesIO()
            cleaner.df.to_csv(csv_buffer, index=False)
            csv_buffer.seek(0)

            base_name = (
                latest_dataset.name.rsplit('.', 1)[0]
                if '.' in latest_dataset.name
                else latest_dataset.name
            )
            base_name = (
                get_valid_filename(os.path.basename(base_name)) or 'dataset'
            )
            filename = f"cleaned_{base_name}.csv"

            new_dataset = Dataset(name=filename)
            if request.user.is_authenticated:
                new_dataset.user = request.user
            new_dataset.file.save(
                filename, ContentFile(csv_buffer.read()), save=False
            )
            new_dataset.save()

            messages.success(
                request, "Data cleaned and saved successfully!"
            )
            return redirect(
                'dashboard_with_id', dataset_id=new_dataset.id
            )
        except Exception:
            logger.exception(
                "Data cleaning failed for dataset id=%s", latest_dataset.id
            )
            messages.error(request, "Data cleaning failed. Please try again.")
            return redirect('dashboard_with_id', dataset_id=dataset_id)

    try:
        analyzer = DataAnalyzer(latest_dataset.file.path)
        quality = analyzer.get_data_quality()
    except Exception:
        logger.exception(
            "Data quality analysis failed for dataset id=%s",
            latest_dataset.id,
        )
        messages.error(
            request, "Unable to load dataset quality information."
        )
        return redirect('dashboard_with_id', dataset_id=dataset_id)

    return render(
        request,
        'core/clean_data.html',
        {
            'dataset': latest_dataset,
            'dataset_id': dataset_id,
            'quality': quality,
        },
    )


# ============================================================
# Media uploads
# ============================================================

def process_media_upload(
    request,
    file_key,
    model_class,
    field_name,
    analyzer_class,
    allowed_exts,
    media_type,
):
    if request.method == 'GET':
        return render(request, f'core/upload_{media_type}.html')

    if request.method == 'POST' and request.FILES.get(file_key):
        uploaded_file = request.FILES[file_key]

        if not uploaded_file.name.lower().endswith(allowed_exts):
            messages.error(
                request,
                f"Invalid {media_type} format! Upload {', '.join(allowed_exts)}.",
            )
            return redirect(request.path)

        if uploaded_file.size > MEDIA_UPLOAD_MAX_BYTES:
            messages.error(
                request, "File too large! Maximum allowed size is 50MB."
            )
            return redirect(request.path)

        try:
            kwargs = {field_name: uploaded_file}
            instance = model_class(name=uploaded_file.name, **kwargs)
            if request.user.is_authenticated:
                instance.user = request.user
            instance.save()
        except Exception:
            logger.exception("Media upload failed for %s", media_type)
            messages.error(request, "Upload failed. Please try again.")
            return redirect(request.path)

        file_path = getattr(instance, field_name).path

        if media_type == 'image':
            try:
                with Image.open(file_path) as img:
                    if img.width > 800 or img.height > 800:
                        img.thumbnail((800, 800))
                        if file_path.lower().endswith(
                            ('.jpg', '.jpeg')
                        ) and img.mode not in ('RGB', 'L'):
                            img = img.convert('RGB')
                        img.save(file_path)
            except Exception:
                logger.exception("Image resize failed for %s", file_path)

        cache.set(
            f'{media_type}_status_{instance.id}',
            'pending',
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        thread = threading.Thread(
            target=process_media_task,
            args=(media_type, instance, analyzer_class, file_path),
            daemon=True,
        )
        thread.start()

        messages.success(
            request,
            f"{media_type.capitalize()} uploaded! Checking authenticity in background...",
        )
        redirect_kwargs = {f'{media_type}_id': instance.id}
        return redirect(f'{media_type}_detail', **redirect_kwargs)

    return redirect(request.path)


@login_required(login_url='login')
def upload_image_view(request):
    return process_media_upload(
        request,
        'image_file',
        ImageDataset,
        'image',
        ImageAnalyzer,
        ('.jpg', '.jpeg', '.png', '.bmp', '.webp'),
        'image',
    )


@login_required(login_url='login')
def upload_audio_view(request):
    return process_media_upload(
        request,
        'audio_file',
        AudioDataset,
        'audio',
        AudioAnalyzer,
        ('.mp3', '.wav', '.m4a', '.ogg', '.flac'),
        'audio',
    )


@login_required(login_url='login')
def upload_video_view(request):
    return process_media_upload(
        request,
        'video_file',
        VideoDataset,
        'video',
        VideoAnalyzer,
        ('.mp4', '.avi', '.mov', '.mkv', '.webm'),
        'video',
    )


# ============================================================
# Detail views
# ============================================================

@login_required(login_url='login')
def image_detail_view(request, image_id):
    try:
        img = _owned_queryset(ImageDataset, request.user).get(id=image_id)
        status = cache.get(f'image_status_{image_id}', 'pending')
        analysis = cache.get(f'image_result_{image_id}')
        return render(
            request,
            'core/image_detail.html',
            {'image': img, 'analysis': analysis, 'status': status},
        )
    except ImageDataset.DoesNotExist:
        status = cache.get(f'image_status_{image_id}', '')
        if 'failed' in status:
            messages.error(
                request,
                f"Security Alert: {status.split('failed: ')[-1]}",
            )
        else:
            messages.error(request, "Image not found or was deleted.")
        return redirect('upload_image')


@login_required(login_url='login')
def audio_detail_view(request, audio_id):
    try:
        audio = _owned_queryset(AudioDataset, request.user).get(id=audio_id)
        status = cache.get(f'audio_status_{audio_id}', 'pending')
        analysis = cache.get(f'audio_result_{audio_id}')
        return render(
            request,
            'core/audio_detail.html',
            {'audio': audio, 'analysis': analysis, 'status': status},
        )
    except AudioDataset.DoesNotExist:
        status = cache.get(f'audio_status_{audio_id}', '')
        if 'failed' in status:
            messages.error(
                request,
                f"Security Alert: {status.split('failed: ')[-1]}",
            )
        else:
            messages.error(request, "Audio not found or was deleted.")
        return redirect('upload_audio')


@login_required(login_url='login')
def video_detail_view(request, video_id):
    try:
        video = _owned_queryset(VideoDataset, request.user).get(id=video_id)
        status = cache.get(f'video_status_{video_id}', 'pending')
        analysis = cache.get(f'video_result_{video_id}')
        return render(
            request,
            'core/video_detail.html',
            {'video': video, 'analysis': analysis, 'status': status},
        )
    except VideoDataset.DoesNotExist:
        status = cache.get(f'video_status_{video_id}', '')
        if 'failed' in status:
            messages.error(
                request,
                f"Security Alert: {status.split('failed: ')[-1]}",
            )
        else:
            messages.error(request, "Video not found or was deleted.")
        return redirect('upload_video')


# ============================================================
# Delete views (also removes file from storage)
# ============================================================

@login_required(login_url='login')
def delete_dataset_view(request, dataset_id):
    if request.method == 'POST':
        dataset = _get_owned_or_404(Dataset, request.user, id=dataset_id)
        try:
            if dataset.file:
                dataset.file.delete(save=False)
        except Exception:
            logger.exception("Failed to delete dataset file id=%s", dataset.id)
        dataset.delete()
        messages.warning(request, "Dataset deleted successfully.")
    return redirect('dataset_list')


@login_required(login_url='login')
def delete_image_view(request, image_id):
    if request.method == 'POST':
        img = _get_owned_or_404(ImageDataset, request.user, id=image_id)
        try:
            if img.image:
                img.image.delete(save=False)
        except Exception:
            logger.exception("Failed to delete image file id=%s", img.id)
        img.delete()
        messages.warning(request, "Image deleted successfully.")
    return redirect('image_list')


@login_required(login_url='login')
def delete_audio_view(request, audio_id):
    if request.method == 'POST':
        audio = _get_owned_or_404(AudioDataset, request.user, id=audio_id)
        try:
            if audio.audio:
                audio.audio.delete(save=False)
        except Exception:
            logger.exception("Failed to delete audio file id=%s", audio.id)
        audio.delete()
        messages.warning(request, "Audio deleted successfully.")
    return redirect('audio_list')


@login_required(login_url='login')
def delete_video_view(request, video_id):
    if request.method == 'POST':
        video = _get_owned_or_404(VideoDataset, request.user, id=video_id)
        try:
            if video.video:
                video.video.delete(save=False)
        except Exception:
            logger.exception("Failed to delete video file id=%s", video.id)
        video.delete()
        messages.warning(request, "Video deleted successfully.")
    return redirect('video_list')


# ============================================================
# List views
# ============================================================

@login_required(login_url='login')
def image_list_view(request):
    images = _owned_queryset(ImageDataset, request.user).order_by('-uploaded_at')
    return render(request, 'core/image_list.html', {'images': images})


@login_required(login_url='login')
def audio_list_view(request):
    audios = _owned_queryset(AudioDataset, request.user).order_by('-uploaded_at')
    return render(request, 'core/audio_list.html', {'audios': audios})


@login_required(login_url='login')
def video_list_view(request):
    videos = _owned_queryset(VideoDataset, request.user).order_by('-uploaded_at')
    return render(request, 'core/video_list.html', {'videos': videos})