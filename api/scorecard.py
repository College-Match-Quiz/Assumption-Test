from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from math import ceil
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache


API_URL = 'https://api.data.gov/ed/collegescorecard/v1/schools'
CACHE_KEY = 'college_scorecard_schools_v3'
CACHE_TTL_SECONDS = 12 * 60 * 60
PROGRAM_CACHE_KEY_PREFIX = 'college_scorecard_programs_v1'
PAGE_SIZE = 100
MAX_PAGES = 100
MAX_CONCURRENT_REQUESTS = 8
FIELDS = ','.join((
    'id',
    'school.name',
    'school.city',
    'school.state',
    'school.school_url',
    'school.locale',
    'school.ownership',
    'school.operating',
    'latest.student.size',
    'latest.cost.tuition.in_state',
    'latest.cost.tuition.out_of_state',
    'latest.cost.avg_net_price.public',
    'latest.cost.avg_net_price.private',
    'latest.admissions.admission_rate.overall',
    'latest.admissions.sat_scores.average.overall',
    'latest.admissions.act_scores.midpoint.cumulative',
))
PROGRAM_FIELDS = ','.join((
    'id',
    'latest.programs.cip_4_digit.code',
    'latest.programs.cip_4_digit.title',
))


class ScorecardError(Exception):
    """Raised when College Scorecard data cannot be retrieved or parsed."""


def _request_page(api_key, page):
    query = urlencode({
        'api_key': api_key,
        'fields': FIELDS,
        'school.operating': 1,
        'per_page': PAGE_SIZE,
        'page': page,
    })
    request = Request(f'{API_URL}?{query}', headers={'User-Agent': 'Unify/1.0'})
    try:
        with urlopen(request, timeout=15) as response:
            data = json.loads(response.read().decode('utf-8'))
    except HTTPError as error:
        raise ScorecardError(
            f'College Scorecard returned HTTP {error.code}. Check the API key and try again.'
        ) from error
    except (URLError, TimeoutError) as error:
        raise ScorecardError('College Scorecard could not be reached. Try again later.') from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ScorecardError('College Scorecard returned an unreadable response.') from error

    if not isinstance(data, dict) or not isinstance(data.get('results'), list):
        raise ScorecardError('College Scorecard returned an unexpected response.')
    return data['results'], data.get('metadata', {})


def get_scorecard_schools():
    api_key = getattr(settings, 'SCORECARD_API_KEY', '')
    if not api_key:
        return None

    cached = cache.get(CACHE_KEY)
    if cached is not None:
        return cached

    schools, metadata = _request_page(api_key, 0)
    total = metadata.get('total')
    if isinstance(total, int):
        page_count = ceil(total / PAGE_SIZE)
        if page_count > MAX_PAGES:
            raise ScorecardError('College Scorecard returned more pages than the service allows.')
        with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_REQUESTS) as executor:
            for records, _ in executor.map(partial(_request_page, api_key), range(1, page_count)):
                schools.extend(records)
    else:
        for page in range(1, MAX_PAGES):
            records, metadata = _request_page(api_key, page)
            schools.extend(records)
            total = metadata.get('total')
            if not records or (isinstance(total, int) and len(schools) >= total):
                break
        else:
            raise ScorecardError('College Scorecard returned more pages than the service allows.')

    cache.set(CACHE_KEY, schools, CACHE_TTL_SECONDS)
    return schools


def _request_program_page(api_key, page, cip_codes):
    query = urlencode({
        'api_key': api_key,
        'school.operating': 1,
        'latest.programs.cip_4_digit.code': ','.join(cip_codes),
        'fields': PROGRAM_FIELDS,
        'per_page': PAGE_SIZE,
        'page': page,
    })
    request = Request(f'{API_URL}?{query}', headers={'User-Agent': 'Unify/1.0'})
    try:
        with urlopen(request, timeout=15) as response:
            data = json.loads(response.read().decode('utf-8'))
    except HTTPError as error:
        raise ScorecardError(
            f'College Scorecard program data returned HTTP {error.code}. Check the API key and try again.'
        ) from error
    except (URLError, TimeoutError) as error:
        raise ScorecardError('College Scorecard program data could not be reached. Try again later.') from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ScorecardError('College Scorecard returned unreadable program data.') from error

    if not isinstance(data, dict) or not isinstance(data.get('results'), list):
        raise ScorecardError('College Scorecard returned an unexpected program-data response.')
    return data['results'], data.get('metadata', {})


def get_program_school_codes(cip_codes):
    api_key = getattr(settings, 'SCORECARD_API_KEY', '')
    if not api_key or not cip_codes:
        return None

    normalized_codes = sorted({
        str(code).strip()
        for code in cip_codes
        if isinstance(code, str) and len(code.strip()) == 4 and code.strip().isdigit()
    })
    if not normalized_codes:
        return None

    cache_key = f'{PROGRAM_CACHE_KEY_PREFIX}_{"_".join(normalized_codes)}'
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    schools, metadata = _request_program_page(api_key, 0, normalized_codes)
    total = metadata.get('total')
    if isinstance(total, int):
        page_count = ceil(total / PAGE_SIZE)
        if page_count > MAX_PAGES:
            raise ScorecardError('College Scorecard returned more program-data pages than the service allows.')
        with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_REQUESTS) as executor:
            for records, _ in executor.map(
                partial(_request_program_page, api_key, cip_codes=normalized_codes),
                range(1, page_count),
            ):
                schools.extend(records)
    else:
        for page in range(1, MAX_PAGES):
            records, metadata = _request_program_page(api_key, page, normalized_codes)
            schools.extend(records)
            total = metadata.get('total')
            if not records or (isinstance(total, int) and len(schools) >= total):
                break
        else:
            raise ScorecardError('College Scorecard returned more program-data pages than the service allows.')

    school_codes = {}
    for school in schools:
        school_id = school.get('id')
        programs = school.get('latest.programs.cip_4_digit', [])
        if school_id is None or not isinstance(programs, list):
            continue
        codes = {
            program.get('code')
            for program in programs
            if isinstance(program, dict) and program.get('code') in normalized_codes
        }
        if codes:
            school_codes[str(school_id)] = sorted(codes)

    cache.set(cache_key, school_codes, CACHE_TTL_SECONDS)
    return school_codes


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _campus_setting(locale):
    if not isinstance(locale, (str, int)):
        return None
    locale_prefix = str(locale)[:1]
    if locale_prefix == '1':
        return 'urban'
    if locale_prefix == '2':
        return 'suburban'
    if locale_prefix in {'3', '4'}:
        return 'rural'
    return None


def _school_website(value):
    if not isinstance(value, str) or not value.strip():
        return None
    website = value.strip()
    if website.startswith('//'):
        return None
    if not website.lower().startswith(('http://', 'https://')):
        if ':' in website.split('/', 1)[0]:
            return None
        website = f'https://{website}'
    try:
        parsed = urlsplit(website)
    except ValueError:
        return None
    if (
        parsed.scheme.lower() not in {'http', 'https'}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        return None
    return website


def normalize_school(record):
    ownership = _number(record.get('school.ownership'))
    public_net_price = _number(record.get('latest.cost.avg_net_price.public'))
    private_net_price = _number(record.get('latest.cost.avg_net_price.private'))
    net_price = public_net_price if ownership == 1 else private_net_price

    name = record.get('school.name')
    if not isinstance(name, str) or not name.strip():
        return None

    city = record.get('school.city')
    state = record.get('school.state')
    location_parts = [value.strip() for value in (city, state) if isinstance(value, str) and value.strip()]
    return {
        'id': record.get('id'),
        'ownership': ownership if ownership in {1, 2, 3} else None,
        'name': name.strip(),
        'website_url': _school_website(record.get('school.school_url')),
        'location': ', '.join(location_parts),
        'state': state.strip().upper() if isinstance(state, str) and state.strip() else None,
        'setting': _campus_setting(record.get('school.locale')),
        'student_size': _number(record.get('latest.student.size')),
        'net_price': net_price,
        'tuition_in_state': _number(record.get('latest.cost.tuition.in_state')),
        'tuition_out_state': _number(record.get('latest.cost.tuition.out_of_state')),
        'admit_rate': _number(record.get('latest.admissions.admission_rate.overall')),
        'sat_average': _number(record.get('latest.admissions.sat_scores.average.overall')),
        'act_midpoint': _number(record.get('latest.admissions.act_scores.midpoint.cumulative')),
    }
