from django.contrib.auth.models import User
from django.core.validators import FileExtensionValidator
from django.db import models


class Dataset(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=255)
    file = models.FileField(
        upload_to='datasets/',
        validators=[FileExtensionValidator(['csv', 'xlsx', 'xls'])],
    )
    uploaded_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return self.name


class MLModel(models.Model):
    name = models.CharField(max_length=255)
    algorithm = models.CharField(max_length=255)
    accuracy = models.FloatField(null=True, blank=True)
    model_file = models.FileField(upload_to='models/')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return f"{self.name} ({self.algorithm})"


class Report(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    title = models.CharField(max_length=255)
    pdf_file = models.FileField(upload_to='reports/')
    generated_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return self.title


class ImageDataset(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=255)
    image = models.ImageField(
        upload_to='images/',
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'bmp', 'webp'])],
    )
    uploaded_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return self.name


class AudioDataset(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=255)
    audio = models.FileField(
        upload_to='audios/',
        validators=[FileExtensionValidator(['mp3', 'wav', 'm4a', 'ogg', 'flac'])],
    )
    uploaded_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return self.name


class VideoDataset(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=255)
    video = models.FileField(
        upload_to='videos/',
        validators=[FileExtensionValidator(['mp4', 'avi', 'mov', 'mkv', 'webm'])],
    )
    uploaded_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return self.name