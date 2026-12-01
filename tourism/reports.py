from decimal import Decimal

from django.db.models import Count, F, Q, Sum

from .models import Booking


def build_report(start, end):
    bookings = Booking.objects.filter(created_at__date__range=(start, end))
    confirmed = Q(status=Booking.Status.CONFIRMED)
    cancelled = Q(status=Booking.Status.CANCELLED)

    totals = bookings.aggregate(
        total=Count('id'),
        confirmed=Count('id', filter=confirmed),
        cancelled=Count('id', filter=cancelled),
        revenue=Sum('total_price', filter=confirmed),
    )

    top_destinations = (
        bookings.filter(confirmed)
        .values(place=F('departure__tour__place__name'), city=F('departure__tour__place__city'))
        .annotate(bookings=Count('id'), travelers=Sum('people_count'))
        .order_by('-bookings', '-travelers', 'place')[:5]
    )

    cancellation_rate = round(totals['cancelled'] / totals['total'] * 100, 1) if totals['total'] else 0

    return {
        'start': start,
        'end': end,
        'total_bookings': totals['total'],
        'confirmed_bookings': totals['confirmed'],
        'cancelled_bookings': totals['cancelled'],
        'cancellation_rate': cancellation_rate,
        'revenue': totals['revenue'] or Decimal('0'),
        'top_destinations': list(top_destinations),
    }
