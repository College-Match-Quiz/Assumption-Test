from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from api.models import QuizHistory, SavedCollege


class AccountFlowTests(TestCase):
    def test_university_directory_page_loads(self):
        response = self.client.get('/universities/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'directory-filters')

    def test_homepage_view_all_links_to_directory(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/universities/"')

    def test_homepage_shows_latest_quiz_matches_for_signed_in_user(self):
        user = get_user_model().objects.create_user(username='home-student', password='test-password')
        self.client.force_login(user)
        results = [
            {'name': 'First Quiz Match', 'location': 'Boston, MA', 'match_percentage': 91.2},
            {'name': 'Second Quiz Match', 'location': 'Ann Arbor, MI', 'match_percentage': 88.4},
            {'name': 'Third Quiz Match', 'location': 'Los Angeles, CA', 'match_percentage': 82.7},
            {'name': 'Fourth Quiz Match', 'location': 'New York, NY', 'match_percentage': 80.1},
        ]
        QuizHistory.objects.create(
            user=user,
            track='freshman',
            answers={},
            results=results,
        )

        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['top_matches'], results[:3])
        self.assertContains(response, 'First Quiz Match')
        self.assertContains(response, '91.2%')
        self.assertNotContains(response, 'Northwood State University')

    def test_homepage_prompts_for_quiz_when_no_personalized_matches_exist(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Take the quiz to see your personalized college matches here.')
        self.assertNotContains(response, 'Northwood State University')

    def test_homepage_search_submits_query_to_university_directory(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="homepage-search" action="/universities/" method="get"')
        self.assertContains(response, 'name="q"')

    def test_homepage_filter_controls_submit_supported_filters(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        for field in ('state', 'type', 'max_price', 'program'):
            self.assertContains(response, f'name="{field}"')

    def test_account_pages_require_login(self):
        for path in ('/saved/', '/history/'):
            response = self.client.get(path)

            self.assertEqual(response.status_code, 302)
            self.assertTrue(response['Location'].startswith('/login/?next='))

    def test_account_pages_show_saved_colleges_and_quiz_history(self):
        user = get_user_model().objects.create_user(username='accountstudent', password='test-password')
        self.client.force_login(user)
        SavedCollege.objects.create(
            user=user,
            college_id='101',
            name='Boston University',
            location='Boston, MA',
        )
        QuizHistory.objects.create(
            user=user,
            track='freshman',
            answers={'preferences': {'majors': ['Computer Science'], 'states': ['MA']}},
            results=[{
                'name': 'Boston University',
                'location': 'Boston, MA',
                'match_percentage': 91.2,
            }],
        )

        saved_response = self.client.get('/saved/')
        history_response = self.client.get('/history/')

        self.assertContains(saved_response, 'Boston University')
        self.assertContains(history_response, 'Computer Science')
        self.assertContains(history_response, '91.2% match')

    def test_quiz_includes_additional_major_choices(self):
        response = self.client.get('/quiz/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="Accounting"')
        self.assertContains(response, 'value="Environmental Science"')
        self.assertContains(response, 'value="Public Health"')
        self.assertContains(response, 'href="/login/?next=/quiz/"')
        self.assertContains(response, 'href="/signup/"')

    def test_authenticated_quiz_shows_username_instead_of_auth_links(self):
        user = get_user_model().objects.create_user(
            username='quizstudent',
            password='A-strong-test-password-482!',
        )
        self.assertTrue(self.client.login(username=user.username, password='A-strong-test-password-482!'))

        response = self.client.get('/quiz/')

        self.assertContains(response, 'quizstudent')
        self.assertNotContains(response, 'href="/login/"')
        self.assertNotContains(response, 'href="/signup/"')

    def test_authenticated_quiz_match_accepts_template_csrf_token(self):
        user = get_user_model().objects.create_user(
            username='quizstudent',
            password='A-strong-test-password-482!',
        )
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(client.login(username=user.username, password='A-strong-test-password-482!'))

        page = client.get('/quiz/')
        self.assertEqual(page.status_code, 200)
        csrf_token = client.cookies['csrftoken'].value

        without_token = client.post('/api/match/', {}, format='json')
        self.assertEqual(without_token.status_code, 403)

        with_token = client.post(
            '/api/match/',
            {},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(with_token.status_code, 200)

    def test_signup_creates_account_and_logs_user_in(self):
        response = self.client.post('/signup/', {
            'username': 'newstudent',
            'password1': 'A-strong-test-password-482!',
            'password2': 'A-strong-test-password-482!',
        })

        self.assertRedirects(response, '/')
        user = get_user_model().objects.get(username='newstudent')
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_login_accepts_valid_credentials(self):
        get_user_model().objects.create_user(
            username='returningstudent',
            password='A-strong-test-password-482!',
        )

        response = self.client.post('/login/', {
            'username': 'returningstudent',
            'password': 'A-strong-test-password-482!',
        })

        self.assertRedirects(response, '/')
        self.assertIn('_auth_user_id', self.client.session)

    def test_login_rejects_invalid_credentials(self):
        response = self.client.post('/login/', {
            'username': 'missingstudent',
            'password': 'wrong-password',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please enter a correct username and password')
        self.assertNotIn('_auth_user_id', self.client.session)