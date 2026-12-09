from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.generic.edit import CreateView
from django.views.decorators.csrf import ensure_csrf_cookie

from api.models import QuizHistory, SavedCollege


class SignUpView(CreateView):
    form_class = UserCreationForm
    template_name = 'signup.html'
    success_url = reverse_lazy('home')

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        return response

def home_page(request):
    top_matches = []
    if request.user.is_authenticated:
        latest_quiz = request.user.quiz_history.first()
        if latest_quiz and isinstance(latest_quiz.results, list):
            top_matches = latest_quiz.results[:3]
    return render(request, 'home_page.html', {'top_matches': top_matches})

def about_page(request):
    return render(request, 'about.html')

def terms_page(request):
    return render(request, 'terms_of_agreement.html')

@ensure_csrf_cookie
def quiz_page(request):
    return render(request, 'quiz.html')

@ensure_csrf_cookie
def universities_page(request):
    return render(request, 'universities.html')


@login_required(login_url='/login/')
def saved_colleges_page(request):
    if request.method == 'POST':
        college_id = request.POST.get('college_id', '')
        SavedCollege.objects.filter(user=request.user, college_id=college_id).delete()
        return redirect('saved-colleges')
    return render(request, 'saved_colleges.html', {
        'saved_colleges': request.user.saved_colleges.all(),
    })


@login_required(login_url='/login/')
def quiz_history_page(request):
    return render(request, 'quiz_history.html', {
        'quiz_history': request.user.quiz_history.all(),
    })
                                                