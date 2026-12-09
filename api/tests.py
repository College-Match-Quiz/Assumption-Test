import json
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase
from django.test import Client, override_settings
from django.core.cache import cache
from unittest.mock import patch

from .models import College, QuizHistory, SavedCollege
from .insights import generate_fit_insights
from .scorecard import (
	CACHE_KEY,
	PROGRAM_CACHE_KEY_PREFIX,
	ScorecardError,
	get_program_school_codes,
	get_scorecard_schools,
	normalize_school,
)


@override_settings(SCORECARD_API_KEY='')
class CollegeMatchTests(APITestCase):
	def setUp(self):
		self.small_class = College.objects.create(
			name='Small Class College',
			location='North',
			setting='urban',
			class_size_avg=15,
			party_score=5,
			residential_rate=60,
			net_price_estimate=20000,
		)
		self.large_class = College.objects.create(
			name='Large Class College',
			location='South',
			setting='urban',
			class_size_avg=60,
			party_score=5,
			residential_rate=60,
			net_price_estimate=20000,
		)

	def test_class_size_preference_affects_ranking_and_explanation(self):
		response = self.client.post('/api/match/', {
			'track': 'freshman',
			'preferences': {'class_size_max': 20},
			'weights': {
				'academics': 0,
				'campus': 1,
				'cost': 0,
				'social': 0,
				'practical': 0,
			},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		matches = response.data['matches']
		self.assertEqual(matches[0]['id'], self.small_class.id)
		self.assertEqual(response.data['source'], 'local')
		self.assertIn('Student population is within your preferred size', matches[0]['matching_factors'])
		large_match = next(match for match in matches if match['id'] == self.large_class.id)
		self.assertIn('Student population is above your preferred size', large_match['mismatches'])

	def test_size_scores_differ_for_colleges_within_the_selected_limit(self):
		small_campus = College.objects.create(
			name='Small Campus',
			location='East',
			setting='urban',
			class_size_avg=3000,
		)
		medium_campus = College.objects.create(
			name='Medium Campus',
			location='West',
			setting='urban',
			class_size_avg=12000,
		)
		response = self.client.post('/api/match/', {
			'preferences': {'student_size_max': 15000},
			'weights': {
				'academics': 0,
				'campus': 1,
				'cost': 0,
				'social': 0,
				'practical': 0,
			},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		matches = {match['id']: match for match in response.data['matches']}
		self.assertGreater(
			matches[small_campus.id]['match_percentage'],
			matches[medium_campus.id]['match_percentage'],
		)

	def test_missing_local_major_data_is_not_reported_as_a_mismatch(self):
		response = self.client.post('/api/match/', {
			'preferences': {'majors': ['Engineering']},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		match = next(
			match for match in response.data['matches']
			if match['id'] == self.small_class.id
		)
		self.assertIn('Program data is unavailable in this local record', match['matching_factors'])
		self.assertNotIn('Does not offer preferred majors', match['mismatches'])

	def test_budget_scores_differ_for_colleges_within_the_selected_limit(self):
		lower_cost = College.objects.create(
			name='Lower Cost College',
			location='East',
			setting='urban',
			net_price_estimate=10000,
		)
		near_budget = College.objects.create(
			name='Near Budget College',
			location='West',
			setting='urban',
			net_price_estimate=25000,
		)
		response = self.client.post('/api/match/', {
			'preferences': {'max_tuition': 30000},
			'weights': {
				'academics': 0,
				'campus': 0,
				'cost': 1,
				'social': 0,
				'practical': 0,
			},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		matches = {match['id']: match for match in response.data['matches']}
		self.assertGreater(
			matches[lower_cost.id]['match_percentage'],
			matches[near_budget.id]['match_percentage'],
		)

	def test_minimum_campus_size_preference_matches_large_enrollment(self):
		large_campus = College.objects.create(
			name='Large Campus College',
			location='West',
			setting='urban',
			class_size_avg=35000,
			party_score=5,
			net_price_estimate=20000,
		)
		response = self.client.post('/api/match/', {
			'track': 'freshman',
			'preferences': {'student_size_min': 30000},
			'importance': {'student_size': 5},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		large_match = next(
			match for match in response.data['matches']
			if match['id'] == large_campus.id
		)
		small_match = next(
			match for match in response.data['matches']
			if match['id'] == self.small_class.id
		)
		self.assertIn('Student population is at least your preferred size', large_match['matching_factors'])
		self.assertIn('Student population is below your preferred size', small_match['mismatches'])
		self.assertGreater(large_match['match_percentage'], small_match['match_percentage'])

	def test_importance_ratings_change_match_ranking(self):
		expensive_small = College.objects.create(
			name='Expensive Small College',
			location='North',
			setting='urban',
			class_size_avg=500,
			party_score=5,
			net_price_estimate=50000,
		)
		affordable_large = College.objects.create(
			name='Affordable Large College',
			location='South',
			setting='urban',
			class_size_avg=5000,
			party_score=5,
			net_price_estimate=10000,
		)
		payload = {
			'track': 'freshman',
			'preferences': {'student_size_max': 1000, 'max_tuition': 20000},
		}

		campus_focused = self.client.post('/api/match/', {
			**payload,
			'importance': {'campus': 5, 'cost': 1},
		}, format='json')
		cost_focused = self.client.post('/api/match/', {
			**payload,
			'importance': {'campus': 1, 'cost': 5},
		}, format='json')

		self.assertEqual(campus_focused.status_code, status.HTTP_200_OK)
		self.assertEqual(cost_focused.status_code, status.HTTP_200_OK)
		campus_order = [match['id'] for match in campus_focused.data['matches']]
		cost_order = [match['id'] for match in cost_focused.data['matches']]
		self.assertLess(campus_order.index(expensive_small.id), campus_order.index(affordable_large.id))
		self.assertLess(cost_order.index(affordable_large.id), cost_order.index(expensive_small.id))

	def test_per_question_importance_ratings_change_match_ranking(self):
		expensive_small = College.objects.create(
			name='Per-question Expensive Small College',
			location='North',
			setting='urban',
			class_size_avg=500,
			party_score=5,
			net_price_estimate=50000,
		)
		affordable_large = College.objects.create(
			name='Per-question Affordable Large College',
			location='South',
			setting='urban',
			class_size_avg=5000,
			party_score=5,
			net_price_estimate=10000,
		)
		payload = {
			'track': 'freshman',
			'preferences': {'student_size_max': 1000, 'max_tuition': 20000},
		}

		size_focused = self.client.post('/api/match/', {
			**payload,
			'importance': {'student_size': 5, 'max_tuition': 1},
		}, format='json')
		cost_focused = self.client.post('/api/match/', {
			**payload,
			'importance': {'student_size': 1, 'max_tuition': 5},
		}, format='json')

		self.assertEqual(size_focused.status_code, status.HTTP_200_OK)
		self.assertEqual(cost_focused.status_code, status.HTTP_200_OK)
		size_order = [match['id'] for match in size_focused.data['matches']]
		cost_order = [match['id'] for match in cost_focused.data['matches']]
		self.assertLess(size_order.index(expensive_small.id), size_order.index(affordable_large.id))
		self.assertLess(cost_order.index(affordable_large.id), cost_order.index(expensive_small.id))

	def test_importance_ratings_must_be_between_one_and_five(self):
		response = self.client.post('/api/match/', {
			'importance': {'cost': 6},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
		self.assertIn('whole number from 1 to 5', response.data['detail'])

	def test_neutral_importance_ratings_preserve_existing_scores(self):
		payload = {
			'track': 'freshman',
			'preferences': {'setting': 'urban', 'student_size_max': 20},
		}
		without_importance = self.client.post('/api/match/', payload, format='json')
		with_neutral_importance = self.client.post('/api/match/', {
			**payload,
			'importance': {
				'academics': 3,
				'campus': 3,
				'location': 3,
				'cost': 3,
				'student_life': 3,
			},
		}, format='json')

		self.assertEqual(with_neutral_importance.status_code, status.HTTP_200_OK)
		self.assertEqual(
			with_neutral_importance.data['matches'],
			without_importance.data['matches'],
		)

	@patch('api.views.get_scorecard_schools')
	def test_scorecard_data_is_used_for_matches(self, get_scorecard_schools):
		get_scorecard_schools.return_value = [
			{
				'id': 101,
				'school.name': 'Small City College',
				'school.school_url': 'www.smallcity.edu/',
				'school.city': 'Boston',
				'school.state': 'MA',
				'school.locale': 11,
				'school.ownership': 1,
				'latest.student.size': 4000,
				'latest.cost.avg_net_price.public': 12000,
				'latest.admissions.admission_rate.overall': 0.4,
			},
			{
				'id': 102,
				'school.name': 'Large Rural College',
				'school.city': 'Ruralville',
				'school.state': 'VT',
				'school.locale': 43,
				'school.ownership': 1,
				'latest.student.size': 25000,
				'latest.cost.avg_net_price.public': 28000,
				'latest.admissions.admission_rate.overall': 0.6,
			},
		]

		with self.settings(SCORECARD_API_KEY='test-key'):
			response = self.client.post('/api/match/', {
				'track': 'freshman',
				'preferences': {
					'setting': 'urban',
					'student_size_max': 5000,
					'max_tuition': 15000,
				},
				'weights': {
					'academics': 0,
					'campus': 0.5,
					'cost': 0.5,
					'social': 0,
					'practical': 0,
				},
			}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertEqual(response.data['source'], 'college_scorecard')
		self.assertEqual(response.data['matches'][0]['id'], 101)
		self.assertEqual(response.data['matches'][0]['location'], 'Boston, MA')
		self.assertEqual(response.data['matches'][0]['website_url'], 'https://www.smallcity.edu/')
		self.assertEqual(response.data['matches'][0]['scorecard_details'], {
			'student_size': 4000,
			'net_price': 12000,
			'admit_rate': 0.4,
		})
		self.assertIn('College Scorecard', response.data['notice'])
		get_scorecard_schools.assert_called_once_with()

	def test_school_website_urls_are_normalized_and_reject_unsafe_schemes(self):
		record = {'school.name': 'Example College'}
		normalized = normalize_school({
			**record,
			'school.school_url': 'www.example.edu/',
		})
		unsafe = normalize_school({
			**record,
			'school.school_url': 'javascript:alert(1)',
		})

		self.assertEqual(normalized['website_url'], 'https://www.example.edu/')
		self.assertIsNone(unsafe['website_url'])

	@patch('api.views.get_scorecard_schools')
	def test_college_directory_includes_official_website_urls(self, get_scorecard_schools):
		get_scorecard_schools.return_value = [{
			'id': 101,
			'school.name': 'Example College',
			'school.school_url': 'www.example.edu/',
		}]

		with self.settings(SCORECARD_API_KEY='test-key'):
			response = self.client.get('/api/colleges/')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertEqual(response.data['results'][0]['website_url'], 'https://www.example.edu/')

	@patch('api.views.get_scorecard_schools')
	def test_sat_and_act_scores_use_reported_school_averages(self, get_scorecard_schools):
		get_scorecard_schools.return_value = [
			{
				'id': 101,
				'school.name': 'Lower Average College',
				'school.city': 'Boston',
				'school.state': 'MA',
				'school.locale': 11,
				'latest.admissions.sat_scores.average.overall': 1200,
				'latest.admissions.act_scores.midpoint.cumulative': 28,
			},
			{
				'id': 102,
				'school.name': 'Higher Average College',
				'school.city': 'Providence',
				'school.state': 'RI',
				'school.locale': 11,
				'latest.admissions.sat_scores.average.overall': 1500,
				'latest.admissions.act_scores.midpoint.cumulative': 32,
			},
		]

		with self.settings(SCORECARD_API_KEY='test-key'):
			response = self.client.post('/api/match/', {
				'preferences': {'sat_score': 1300, 'act_score': 30},
			}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		matches = {match['id']: match for match in response.data['matches']}
		self.assertGreater(
			matches[101]['match_percentage'],
			matches[102]['match_percentage'],
		)
		self.assertEqual(matches[101]['scorecard_details']['sat_average'], 1200)
		self.assertEqual(matches[101]['scorecard_details']['act_midpoint'], 28)
		self.assertIn(
			'SAT score is at or above the school-reported average',
			matches[101]['matching_factors'],
		)
		self.assertIn(
			'ACT score is below the school-reported composite midpoint',
			matches[102]['mismatches'],
		)
		self.assertIn('not used to predict admission', response.data['notice'])

	def test_invalid_sat_and_act_scores_are_rejected(self):
		for preferences in ({'sat_score': 395}, {'act_score': 37}):
			with self.subTest(preferences=preferences):
				response = self.client.post(
					'/api/match/',
					{'preferences': preferences},
					format='json',
				)

				self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
				self.assertIn('score must be a whole number', response.data['detail'])

	@patch('api.views.get_scorecard_schools')
	def test_multiple_state_preferences_filter_scorecard_matches(self, get_scorecard_schools):
		get_scorecard_schools.return_value = [
			{
				'id': 101,
				'school.name': 'Alabama College',
				'school.city': 'Birmingham',
				'school.state': 'AL',
				'school.locale': 11,
			},
			{
				'id': 102,
				'school.name': 'Vermont College',
				'school.city': 'Burlington',
				'school.state': 'VT',
				'school.locale': 11,
			},
			{
				'id': 103,
				'school.name': 'Massachusetts College',
				'school.city': 'Boston',
				'school.state': 'MA',
				'school.locale': 11,
			},
		]

		with self.settings(SCORECARD_API_KEY='test-key'):
			response = self.client.post('/api/match/', {
				'preferences': {'states': ['ma', 'vt']},
			}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertEqual(
			{match['state'] for match in response.data['matches']},
			{'MA', 'VT'},
		)
		self.assertEqual(len(response.data['matches']), 2)

	@patch('api.views.get_scorecard_schools')
	def test_no_matches_in_preferred_states_falls_back_to_nationwide(self, get_scorecard_schools):
		get_scorecard_schools.return_value = [
			{
				'id': 101,
				'school.name': 'California College',
				'school.city': 'Los Angeles',
				'school.state': 'CA',
				'school.locale': 11,
			},
			{
				'id': 102,
				'school.name': 'Oregon College',
				'school.city': 'Portland',
				'school.state': 'OR',
				'school.locale': 11,
			},
		]

		with self.settings(SCORECARD_API_KEY='test-key'):
			response = self.client.post('/api/match/', {
				'preferences': {'states': ['NY', 'MA']},
			}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertEqual(
			{match['state'] for match in response.data['matches']},
			{'CA', 'OR'},
		)
		self.assertIn('best-scoring options nationwide', response.data['notice'])

	def test_more_than_five_preferred_states_are_rejected(self):
		response = self.client.post('/api/match/', {
			'preferences': {'states': ['AL', 'AK', 'AZ', 'AR', 'CA', 'CO']},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
		self.assertIn('no more than five', response.data['detail'])

	def test_invalid_preferred_state_is_rejected(self):
		response = self.client.post('/api/match/', {
			'preferences': {'states': ['XX']},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
		self.assertIn('valid U.S. state abbreviation', response.data['detail'])

	@patch('api.views.get_scorecard_schools')
	def test_unfiltered_matches_include_multiple_states(self, get_scorecard_schools):
		get_scorecard_schools.return_value = [
			{
				'id': index,
				'school.name': f'{state} College {index}',
				'school.city': 'College Town',
				'school.state': state,
				'school.locale': 11,
			}
			for index, state in enumerate(['AL', 'AL', 'AL', 'VT', 'CA', 'WA', 'OR'])
		]

		with self.settings(SCORECARD_API_KEY='test-key'):
			response = self.client.post('/api/match/', {}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		states = [match['state'] for match in response.data['matches']]
		self.assertEqual(len(states), len(set(states)))

	@patch('api.views.get_scorecard_schools', side_effect=ScorecardError('Scorecard unavailable'))
	def test_scorecard_errors_are_reported_instead_of_using_local_data(self, get_scorecard_schools):
		with self.settings(SCORECARD_API_KEY='test-key'):
			response = self.client.post('/api/match/', {}, format='json')

		self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
		self.assertEqual(response.data['detail'], 'Scorecard unavailable')
		get_scorecard_schools.assert_called_once_with()

	def test_college_directory_returns_paginated_local_records(self):
		response = self.client.get('/api/colleges/', {'page_size': 1})

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertEqual(response.data['source'], 'local')
		self.assertEqual(response.data['count'], 2)
		self.assertEqual(response.data['page_size'], 1)
		self.assertEqual(len(response.data['results']), 1)

	def test_pre_med_interest_is_acknowledged_but_not_scored(self):
		response = self.client.post('/api/match/', {
			'track': 'freshman',
			'preferences': {'pre_med_track': True},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertIn('pre-med interest is noted', response.data['notice'])
		self.assertIn('not included in this match score', response.data['notice'])

	def test_local_party_sample_ratings_do_not_change_scores(self):
		low_party = College.objects.create(
			name='Low Party Rating College',
			location='North',
			setting='urban',
			party_score=1,
		)
		high_party = College.objects.create(
			name='High Party Rating College',
			location='South',
			setting='urban',
			party_score=10,
		)
		response = self.client.post('/api/match/', {
			'preferences': {'party_pref': 'low'},
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		results = {match['id']: match for match in response.data['matches']}
		self.assertEqual(
			results[low_party.id]['match_percentage'],
			results[high_party.id]['match_percentage'],
		)
		self.assertIn('not scored', response.data['notice'])
		self.assertIn(
			'Social-scene preference is not scored because reliable school-level data is unavailable',
			results[high_party.id]['matching_factors'],
		)

	@patch('api.views.get_program_school_codes', return_value={'101': ['1107']})
	@patch('api.views.get_scorecard_schools')
	def test_scorecard_program_data_affects_major_match_without_false_mismatches(
		self,
		get_scorecard_schools,
		get_program_school_codes,
	):
		get_scorecard_schools.return_value = [
			{
				'id': 101,
				'school.name': 'Computer Science College',
				'school.city': 'Los Angeles',
				'school.state': 'CA',
				'school.locale': 11,
			},
			{
				'id': 102,
				'school.name': 'Unverified Programs College',
				'school.city': 'San Diego',
				'school.state': 'CA',
				'school.locale': 11,
			},
		]

		with self.settings(SCORECARD_API_KEY='test-key'):
			response = self.client.post('/api/match/', {
				'preferences': {'states': ['CA'], 'majors': ['Computer Science']},
			}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		matches = {match['id']: match for match in response.data['matches']}
		self.assertEqual(response.data['matches'][0]['id'], 101)
		self.assertIn('Scorecard reports related programs: Computer Science', matches[101]['matching_factors'])
		self.assertIn('does not confirm the college lacks that program', matches[102]['matching_factors'][0])
		self.assertNotIn('Does not offer preferred majors', matches[102]['mismatches'])
		get_program_school_codes.assert_called_once_with({'1101', '1107', '1108', '1109', '1110'})

	def test_college_directory_filters_scorecard_records(self):
		records = [{
			'id': 101,
			'school.name': 'City College',
			'school.city': 'Boston',
			'school.state': 'MA',
			'school.locale': 11,
			'school.ownership': 1,
			'latest.student.size': 4000,
			'latest.cost.avg_net_price.public': 12000,
		}]
		with self.settings(SCORECARD_API_KEY='test-key'):
			with patch('api.views.get_scorecard_schools', return_value=records):
				response = self.client.get('/api/colleges/', {'q': 'Boston', 'setting': 'urban'})

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertEqual(response.data['source'], 'college_scorecard')
		self.assertEqual(response.data['results'][0]['name'], 'City College')

	@patch('api.views.get_program_school_codes', return_value={'101': ['1107']})
	@patch('api.views.get_scorecard_schools')
	def test_college_directory_applies_homepage_filters(self, get_scorecard_schools, get_program_school_codes):
		get_scorecard_schools.return_value = [
			{
				'id': 101,
				'school.name': 'Public City College',
				'school.city': 'Boston',
				'school.state': 'MA',
				'school.locale': 11,
				'school.ownership': 1,
				'latest.student.size': 4000,
				'latest.cost.avg_net_price.public': 12000,
			},
			{
				'id': 102,
				'school.name': 'Private City College',
				'school.city': 'Boston',
				'school.state': 'MA',
				'school.locale': 11,
				'school.ownership': 2,
				'latest.student.size': 3000,
				'latest.cost.avg_net_price.private': 9000,
			},
		]
		with self.settings(SCORECARD_API_KEY='test-key'):
			response = self.client.get('/api/colleges/', {
				'state': 'MA',
				'type': 'public',
				'max_price': '15000',
				'program': 'Computer Science',
			})

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertEqual([college['name'] for college in response.data['results']], ['Public City College'])
		self.assertEqual(response.data['results'][0]['ownership'], 'Public')
		get_program_school_codes.assert_called_once_with({'1101', '1107', '1108', '1109', '1110'})

	def test_school_type_filter_requires_scorecard_data(self):
		response = self.client.get('/api/colleges/', {'type': 'public'})

		self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
		self.assertIn('requires College Scorecard data', response.data['detail'])


class SavedCollegeTests(APITestCase):
	def setUp(self):
		self.user = get_user_model().objects.create_user(username='savedstudent', password='test-password')
		self.other_user = get_user_model().objects.create_user(username='otherstudent', password='test-password')

	def test_saved_college_is_private_to_its_user(self):
		self.client.force_authenticate(user=self.user)
		response = self.client.post('/api/saved-colleges/', {
			'id': 101,
			'name': 'Boston University',
			'location': 'Boston, MA',
			'website_url': 'https://www.bu.edu/',
			'ownership': 'Private',
			'net_price': 36503,
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_201_CREATED)
		self.client.force_authenticate(user=self.other_user)
		other_response = self.client.get('/api/saved-colleges/')
		self.assertEqual(other_response.data['results'], [])
		self.assertEqual(SavedCollege.objects.count(), 1)

	def test_saved_college_rejects_unsafe_website(self):
		self.client.force_authenticate(user=self.user)
		response = self.client.post('/api/saved-colleges/', {
			'id': 101,
			'name': 'Example College',
			'website_url': 'javascript:alert(1)',
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
		self.assertEqual(SavedCollege.objects.count(), 0)

	def test_anonymous_user_cannot_save_college(self):
		response = self.client.post('/api/saved-colleges/', {
			'id': 101,
			'name': 'Example College',
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

	def test_signed_in_browser_can_save_with_csrf_token(self):
		client = Client(enforce_csrf_checks=True)
		client.force_login(self.user)
		client.get('/quiz/')
		csrf_token = client.cookies['csrftoken'].value

		response = client.post(
			'/api/saved-colleges/',
			json.dumps({'id': 101, 'name': 'Boston University'}),
			content_type='application/json',
			HTTP_X_CSRFTOKEN=csrf_token,
		)

		self.assertEqual(response.status_code, status.HTTP_201_CREATED)
		self.assertEqual(SavedCollege.objects.get(user=self.user).name, 'Boston University')


class QuizHistoryTests(APITestCase):
	@override_settings(SCORECARD_API_KEY='')
	def test_authenticated_match_is_saved_to_quiz_history(self):
		user = get_user_model().objects.create_user(username='quizstudent', password='test-password')
		College.objects.create(
			name='History College',
			location='Boston, MA',
			setting='urban',
			net_price_estimate=12000,
			majors='computer science',
		)
		client = Client(enforce_csrf_checks=True)
		client.force_login(user)
		client.get('/quiz/')
		csrf_token = client.cookies['csrftoken'].value

		response = client.post(
			'/api/match/',
			json.dumps({
				'track': 'freshman',
				'preferences': {'majors': ['Computer Science'], 'states': ['MA']},
			}),
			content_type='application/json',
			HTTP_X_CSRFTOKEN=csrf_token,
		)

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		history = QuizHistory.objects.get(user=user)
		self.assertEqual(history.answers['preferences']['majors'], ['Computer Science'])
		self.assertEqual(history.results[0]['name'], 'History College')


@override_settings(SCORECARD_API_KEY='test-key')
class ScorecardFetchingTests(APITestCase):
	def test_fetches_all_reported_pages_and_caches_results(self):
		cache.delete(CACHE_KEY)

		def request_page(api_key, page):
			return ([{'page': page}], {'total': 250})

		with patch('api.scorecard._request_page', side_effect=request_page) as mock_request:
			schools = get_scorecard_schools()

		self.assertEqual(schools, [{'page': 0}, {'page': 1}, {'page': 2}])
		self.assertEqual(
			sorted(call.args[1] for call in mock_request.call_args_list),
			[0, 1, 2],
		)
		request_count = mock_request.call_count
		self.assertEqual(get_scorecard_schools(), schools)
		self.assertEqual(mock_request.call_count, request_count)

	def test_fetches_and_caches_selected_program_school_codes(self):
		cache_key = f'{PROGRAM_CACHE_KEY_PREFIX}_1107_5203'
		cache.delete(cache_key)
		with patch('api.scorecard._request_program_page', return_value=(
			[
				{
					'id': 101,
					'latest.programs.cip_4_digit': [
						{'code': '1107', 'title': 'Computer Science.'},
						{'code': '5203', 'title': 'Accounting.'},
					],
				},
				{
					'id': 102,
					'latest.programs.cip_4_digit': [
						{'code': '1101', 'title': 'Computer and Information Sciences.'},
					],
				},
			],
			{'total': 2},
		)) as request_page:
			programs = get_program_school_codes({'5203', '1107'})
			self.assertEqual(get_program_school_codes({'1107', '5203'}), programs)

		self.assertEqual(programs, {'101': ['1107', '5203']})
		request_page.assert_called_once_with('test-key', 0, ['1107', '5203'])


class AIInsightTests(APITestCase):
	def test_ai_insight_endpoint_returns_insights_for_matches(self):
		matches = [{
			'id': 101,
			'name': 'Example College',
			'location': 'Albany, NY',
			'match_percentage': 80,
			'scorecard_details': {'student_size': 5000},
			'matching_factors': ['Enrollment meets your preference'],
			'mismatches': [],
		}]
		with patch('api.views.generate_fit_insights', return_value={'101': 'A small-campus fit.'}) as generate:
			response = self.client.post('/api/insights/', {
				'track': 'freshman',
				'preferences': {'states': ['NY', 'MA']},
				'importance': {'cost': 5},
				'matches': matches,
			}, format='json')

		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertEqual(response.data['insights'], {'101': 'A small-campus fit.'})
		generate.assert_called_once_with({'states': ['NY', 'MA']}, 'freshman', [], matches, {'cost': 5})

	@override_settings(AI_API_KEY='', OPENAI_API_KEY='')
	def test_ai_insights_report_missing_key(self):
		response = self.client.post('/api/insights/', {
			'preferences': {},
			'matches': [{'id': 1, 'name': 'Example College'}],
		}, format='json')

		self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
		self.assertIn('AI_API_KEY', response.data['detail'])
		self.assertIn('https://aistudio.google.com/apikey', response.data['detail'])

	@override_settings(AI_API_KEY='', OPENAI_API_KEY='')
	def test_ai_insights_are_rate_limited(self):
		self.client.defaults['REMOTE_ADDR'] = '198.51.100.77'
		payload = {
			'preferences': {},
			'matches': [{'id': 1, 'name': 'Example College'}],
		}
		responses = [
			self.client.post('/api/insights/', payload, format='json').status_code
			for _ in range(6)
		]
		self.assertEqual(
			responses,
			[status.HTTP_503_SERVICE_UNAVAILABLE] * 5 + [status.HTTP_429_TOO_MANY_REQUESTS],
		)

	@override_settings(
		AI_API_KEY='test-key',
		AI_API_BASE_URL='https://example.test/v1/',
		AI_MODEL='test-model',
	)
	def test_ai_service_sends_limited_quiz_context_and_parses_response(self):
		class FakeResponse:
			def __enter__(self):
				return self

			def __exit__(self, *args):
				return False

			def read(self):
				return json.dumps({
					'choices': [{
						'message': {
							'content': json.dumps({
								'insights': [{
									'id': '101',
									'insight': 'Its enrollment is within your preferred range.',
								}],
							}),
						},
					}],
				}).encode()

		matches = [{
			'id': 101,
			'name': 'Example College',
			'location': 'Albany, NY',
			'match_percentage': 80,
			'scorecard_details': {'student_size': 5000, 'untrusted': 'ignored'},
			'matching_factors': ['Enrollment meets your preference'],
			'mismatches': [],
		}]
		with patch('api.insights.urlopen', return_value=FakeResponse()) as urlopen:
			insights = generate_fit_insights(
				{'states': ['NY', 'MA'], 'unrelated': 'ignored'},
				'freshman',
				[],
				matches,
				{'cost': 5, 'student_life': True, 'unrecognized': 4},
			)

		request = urlopen.call_args.args[0]
		self.assertEqual(request.full_url, 'https://example.test/v1/chat/completions')
		payload = json.loads(request.data)
		user_context = json.loads(payload['messages'][1]['content'])
		self.assertEqual(insights, {'101': 'Its enrollment is within your preferred range.'})
		self.assertEqual(request.get_header('Authorization'), 'Bearer test-key')
		self.assertEqual(payload['model'], 'test-model')
		self.assertEqual(user_context['preferences'], {'states': ['NY', 'MA']})
		self.assertEqual(user_context['importance'], {'cost': 5})
		self.assertEqual(user_context['matches'][0]['scorecard_details'], {'student_size': 5000})
