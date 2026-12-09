from urllib.parse import urlsplit

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import SavedCollege


def _saved_college_data(college):
    return {
        'id': college.college_id,
        'name': college.name,
        'location': college.location,
        'website_url': college.website_url,
        'ownership': college.ownership,
        'setting': college.setting,
        'net_price': college.net_price,
        'saved_at': college.saved_at.isoformat(),
    }


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def saved_colleges(request):
    if request.method == 'GET':
        return Response({
            'status': 'success',
            'results': [_saved_college_data(college) for college in request.user.saved_colleges.all()],
        })

    data = request.data
    if not isinstance(data, dict):
        return Response(
            {'status': 'error', 'detail': 'College details must be an object.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    college_id = data.get('id')
    name = data.get('name')
    if (
        isinstance(college_id, bool)
        or not isinstance(college_id, (int, str))
        or not str(college_id).strip()
        or len(str(college_id)) > 100
    ):
        return Response(
            {'status': 'error', 'detail': 'A valid college id is required.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 200:
        return Response(
            {'status': 'error', 'detail': 'A college name of up to 200 characters is required.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    location = data.get('location', '')
    website_url = data.get('website_url', '')
    ownership = data.get('ownership', '')
    setting = data.get('setting', '')
    net_price = data.get('net_price')
    if not isinstance(location, str) or len(location) > 150:
        return Response(
            {'status': 'error', 'detail': 'College location is invalid.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not isinstance(website_url, str) or len(website_url) > 500:
        return Response(
            {'status': 'error', 'detail': 'College website is invalid.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if website_url:
        try:
            parsed_url = urlsplit(website_url)
            valid_website = (
                parsed_url.scheme.lower() in {'http', 'https'}
                and parsed_url.hostname
                and not parsed_url.username
                and not parsed_url.password
            )
        except ValueError:
            valid_website = False
        if not valid_website:
            return Response(
                {'status': 'error', 'detail': 'College website must be a safe HTTP(S) URL.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
    if not isinstance(ownership, str) or ownership not in {'', 'Public', 'Private'}:
        return Response(
            {'status': 'error', 'detail': 'College type is invalid.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not isinstance(setting, str) or len(setting) > 50:
        return Response(
            {'status': 'error', 'detail': 'College setting is invalid.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if net_price is not None and (
        isinstance(net_price, bool)
        or not isinstance(net_price, int)
        or net_price < 0
    ):
        return Response(
            {'status': 'error', 'detail': 'Net price must be a non-negative whole number.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    college, created = SavedCollege.objects.update_or_create(
        user=request.user,
        college_id=str(college_id).strip(),
        defaults={
            'name': name.strip(),
            'location': location.strip(),
            'website_url': website_url,
            'ownership': ownership,
            'setting': setting,
            'net_price': net_price,
        },
    )
    return Response(
        {'status': 'success', 'college': _saved_college_data(college)},
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def remove_saved_college(request, college_id):
    deleted, _ = SavedCollege.objects.filter(user=request.user, college_id=college_id).delete()
    if not deleted:
        return Response(
            {'status': 'error', 'detail': 'Saved college not found.'},
            status=status.HTTP_404_NOT_FOUND,
        )
    return Response(status=status.HTTP_204_NO_CONTENT)
