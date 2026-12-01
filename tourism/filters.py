from django.db.models import Q

from .models import Season

SORT_OPTIONS = {
    'newest': '-created_at',
    'price': 'base_price',
    '-price': '-base_price',
    'rating': 'average_rating',
    '-rating': '-average_rating',
}


def filter_tours(tours, filters):
    search = filters.get('search')
    if search:
        tours = tours.filter(
            Q(title__icontains=search)
            | Q(description__icontains=search)
            | Q(place__name__icontains=search)
            | Q(place__city__icontains=search)
        )

    city = filters.get('city')
    if city:
        tours = tours.filter(place__city__iexact=city)

    if 'category' in filters:
        tours = tours.filter(place__category_id=filters['category'])

    if 'min_price' in filters:
        tours = tours.filter(base_price__gte=filters['min_price'])

    if 'max_price' in filters:
        tours = tours.filter(base_price__lte=filters['max_price'])

    season = filters.get('season')
    if season:
        tours = tours.filter(Q(season=season) | Q(season=Season.ALL))

    if 'min_rating' in filters:
        tours = tours.filter(average_rating__gte=filters['min_rating'])

    return tours.order_by(SORT_OPTIONS[filters.get('ordering') or 'newest'], 'id')
