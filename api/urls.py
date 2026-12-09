from django.urls import path
from .account_views import remove_saved_college, saved_colleges
from .views import calculate_matches, generate_ai_insights, list_colleges

urlpatterns = [
    path('colleges/', list_colleges, name='list_colleges'),
    path('match/', calculate_matches, name='calculate_matches'),
    path('insights/', generate_ai_insights, name='generate_ai_insights'),
    path('saved-colleges/', saved_colleges, name='saved_colleges'),
    path('saved-colleges/<str:college_id>/', remove_saved_college, name='remove_saved_college'),
]