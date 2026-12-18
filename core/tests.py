import os
import shutil
import tempfile
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import (
    AudioDataset,
    Dataset,
    ImageDataset,
    MLModel,
    Report,
    VideoDataset,
)
from .views import process_media_task


class TempMediaMixin:
    """Isolate MEDIA_ROOT for tests to avoid polluting repo media/ folder."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._temp_media = tempfile.mkdtemp(prefix='bsp_test_media_')
        cls._media_override = override_settings(MEDIA_ROOT=cls._temp_media)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_override.disable()
        shutil.rmtree(cls._temp_media, ignore_errors=True)
        super().tearDownClass()


class ModelTestCase(TestCase):
    """Test core models."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='testuser',
            email='test@test.com',
            password='TestPass@123',
        )

    def test_dataset_creation(self):
        dataset = Dataset.objects.create(name='test.csv', user=self.user)
        self.assertEqual(dataset.name, 'test.csv')
        self.assertEqual(dataset.user, self.user)
        self.assertEqual(Dataset.objects.count(), 1)

    def test_ml_model_creation(self):
        ml_model = MLModel.objects.create(
            name='test_model',
            algorithm='RandomForest',
            accuracy=0.95,
        )
        self.assertEqual(ml_model.algorithm, 'RandomForest')
        self.assertEqual(ml_model.accuracy, 0.95)

    def test_image_dataset_creation(self):
        img = ImageDataset.objects.create(name='test.jpg', user=self.user)
        self.assertEqual(img.name, 'test.jpg')

    def test_audio_dataset_creation(self):
        audio = AudioDataset.objects.create(name='test.mp3', user=self.user)
        self.assertEqual(audio.name, 'test.mp3')

    def test_video_dataset_creation(self):
        video = VideoDataset.objects.create(name='test.mp4', user=self.user)
        self.assertEqual(video.name, 'test.mp4')


class AuthenticationTestCase(TestCase):
    """Test authentication & authorization."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='testuser',
            password='TestPass@123',
        )

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_dashboard_accessible_after_login(self):
        self.client.login(username='testuser', password='TestPass@123')
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)

    def test_signup_creates_user(self):
        self.client.post(reverse('signup'), {
            'username': 'newuser',
            'password1': 'NewPass@123',
            'password2': 'NewPass@123',
        })
        self.assertEqual(User.objects.filter(username='newuser').count(), 1)

    def test_login_works(self):
        response = self.client.post(reverse('login'), {
            'username': 'testuser',
            'password': 'TestPass@123',
        })
        self.assertEqual(response.status_code, 302)

    def test_logout_works(self):
        self.client.login(username='testuser', password='TestPass@123')
        response = self.client.post(reverse('logout'))
        self.assertEqual(response.status_code, 302)


class AuthSecurityTestCase(TestCase):
    """Auth security edge cases."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='testuser',
            password='TestPass@123',
        )

    def test_login_ignores_external_next(self):
        response = self.client.post(reverse('login'), {
            'username': 'testuser',
            'password': 'TestPass@123',
            'next': 'https://evil.example.com/phish',
        })
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('evil.example.com', response.url)
        self.assertEqual(response.url, reverse('dashboard'))

    def test_invalid_login_shows_error(self):
        response = self.client.post(reverse('login'), {
            'username': 'testuser',
            'password': 'WrongPassword!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())


class ViewTestCase(TestCase):
    """Test views & URL access."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='testuser',
            password='TestPass@123',
        )
        self.client.login(username='testuser', password='TestPass@123')

    def test_upload_image_page_accessible(self):
        response = self.client.get(reverse('upload_image'))
        self.assertEqual(response.status_code, 200)

    def test_upload_audio_page_accessible(self):
        response = self.client.get(reverse('upload_audio'))
        self.assertEqual(response.status_code, 200)

    def test_upload_video_page_accessible(self):
        response = self.client.get(reverse('upload_video'))
        self.assertEqual(response.status_code, 200)

    def test_dataset_list_accessible(self):
        response = self.client.get(reverse('dataset_list'))
        self.assertEqual(response.status_code, 200)

    def test_merge_page_accessible(self):
        response = self.client.get(reverse('merge_datasets'))
        self.assertEqual(response.status_code, 200)


class UploadTestCase(TempMediaMixin, TestCase):
    """Test file upload functionality."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='testuser',
            password='TestPass@123',
        )
        self.client.login(username='testuser', password='TestPass@123')

    def test_csv_upload_creates_dataset(self):
        csv_content = b"name,age,salary\nMunish,25,30000\nRaj,30,45000"
        csv_file = SimpleUploadedFile(
            'test.csv', csv_content, content_type='text/csv'
        )
        response = self.client.post(
            reverse('upload_dataset'), {'dataset_file': csv_file}
        )
        self.assertEqual(Dataset.objects.count(), 1)
        self.assertEqual(response.status_code, 302)

    def test_invalid_extension_rejected(self):
        bad_file = SimpleUploadedFile(
            'malware.exe', b'not allowed', content_type='application/octet-stream'
        )
        response = self.client.post(
            reverse('upload_dataset'), {'dataset_file': bad_file}
        )
        self.assertEqual(Dataset.objects.count(), 0)
        self.assertEqual(response.status_code, 302)


class OwnershipSecurityTestCase(TempMediaMixin, TestCase):
    """IDOR protection tests."""

    def setUp(self):
        self.client = Client()
        self.user1 = User.objects.create_user(
            username='user1', password='TestPass@123'
        )
        self.user2 = User.objects.create_user(
            username='user2', password='TestPass@123'
        )
        self.dataset = Dataset.objects.create(
            name='secret.csv', user=self.user1
        )

    def test_other_user_cannot_view_dataset(self):
        self.client.login(username='user2', password='TestPass@123')
        response = self.client.get(
            reverse('dashboard_with_id', args=[self.dataset.id])
        )
        self.assertEqual(response.status_code, 404)

    def test_other_user_cannot_delete_dataset(self):
        self.client.login(username='user2', password='TestPass@123')
        response = self.client.post(
            reverse('delete_dataset', args=[self.dataset.id])
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Dataset.objects.filter(id=self.dataset.id).exists())


class DatasetLimitsAndCleanupTestCase(TempMediaMixin, TestCase):
    """Merge limit + delete file cleanup."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='testuser', password='TestPass@123'
        )
        self.client.login(username='testuser', password='TestPass@123')

    def test_merge_more_than_limit_rejected(self):
        for i in range(11):
            Dataset.objects.create(
                name=f'd{i}.csv', user=self.user
            )
        ids = [str(d.id) for d in Dataset.objects.all()]
        response = self.client.post(
            reverse('merge_datasets'), {'selected_datasets': ids}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Dataset.objects.count(), 11)

    def test_delete_dataset_removes_file_from_disk(self):
        upload = SimpleUploadedFile(
            'cleanup.csv', b'a,b\n1,2', content_type='text/csv'
        )
        dataset = Dataset.objects.create(
            name='cleanup.csv', user=self.user, file=upload
        )
        dataset_id = dataset.id
        file_path = dataset.file.path
        self.assertTrue(os.path.exists(file_path))

        response = self.client.post(
            reverse('delete_dataset', args=[dataset_id])
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Dataset.objects.filter(id=dataset_id).exists())
        self.assertFalse(os.path.exists(file_path))


class MediaSecurityTaskTestCase(TempMediaMixin, TestCase):
    """Fail-closed security check when checker raises exception."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username='testuser', password='TestPass@123'
        )
        self.img = ImageDataset.objects.create(
            name='x.jpg',
            user=self.user,
            image=SimpleUploadedFile(
                'x.jpg', b'fakebytes', content_type='image/jpeg'
            ),
        )
        self.img_id = self.img.id
        self.path = self.img.image.path

    @patch(
        'core.views.security_checker.check_image_safety',
        side_effect=RuntimeError('detector crash'),
    )
    def test_security_exception_rejects_media(self, mock_check):
        from analytics.image_analyzer import ImageAnalyzer

        process_media_task('image', self.img, ImageAnalyzer, self.path)

        self.assertFalse(ImageDataset.objects.filter(id=self.img_id).exists())
        self.assertFalse(os.path.exists(self.path))
        status = cache.get(f'image_status_{self.img_id}')
        self.assertTrue(status and status.startswith('failed:'))