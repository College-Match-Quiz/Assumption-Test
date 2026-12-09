from django.conf import settings
from django.db import models

class College(models.Model):
    name = models.CharField(max_length=200)
    location = models.CharField(max_length=100)
    setting = models.CharField(max_length=50)
    class_size_avg = models.IntegerField(null=True, blank=True)
    party_score = models.IntegerField(default=5, null=True, blank=True)
    tuition_in_state = models.IntegerField(null=True, blank=True)
    tuition_out_state = models.IntegerField(null=True, blank=True)
    transfer_friendly = models.BooleanField(default=False)
    majors = models.TextField(blank=True, default='')  # comma-separated simple list
    residential_rate = models.IntegerField(null=True, blank=True)
    admit_rate = models.FloatField(null=True, blank=True)
    net_price_estimate = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return self.name


class SavedCollege(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='saved_colleges')
    college_id = models.CharField(max_length=100)
    name = models.CharField(max_length=200)
    location = models.CharField(max_length=150, blank=True)
    website_url = models.URLField(max_length=500, blank=True)
    ownership = models.CharField(max_length=10, blank=True)
    setting = models.CharField(max_length=50, blank=True)
    net_price = models.PositiveIntegerField(null=True, blank=True)
    saved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-saved_at',)
        constraints = [
            models.UniqueConstraint(fields=('user', 'college_id'), name='unique_saved_college_per_user'),
        ]

    def __str__(self):
        return f'{self.name} saved by {self.user}'


class QuizHistory(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='quiz_history')
    track = models.CharField(max_length=20)
    answers = models.JSONField(default=dict)
    results = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return f'{self.user} quiz from {self.created_at:%Y-%m-%d}'