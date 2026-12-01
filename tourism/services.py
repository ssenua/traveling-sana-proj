from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import Booking, Departure, DiscountCode


class BookingError(Exception):
    pass


@transaction.atomic
def create_booking(user, departure_id, people_count, code=None):
    departure = Departure.objects.select_for_update().filter(pk=departure_id).first()
    if departure is None:
        raise BookingError('Departure not found.')

    tour = departure.tour
    if not (tour.is_approved and tour.is_active):
        raise BookingError('This tour is not available for booking.')
    if departure.date < timezone.localdate():
        raise BookingError('This departure date has already passed.')
    if people_count > departure.remaining_seats:
        raise BookingError(f'Only {departure.remaining_seats} seats are left for this date.')

    unit_price = tour.price_for(departure.date)
    subtotal = unit_price * people_count
    discount = None
    discount_amount = Decimal('0')

    if code:
        discount = DiscountCode.objects.select_for_update().filter(code__iexact=code).first()
        if discount is None or not discount.is_usable():
            raise BookingError('The discount code is invalid, expired or fully used.')
        discount_amount = discount.discount_for(subtotal)
        discount.used_count += 1
        discount.save(update_fields=['used_count'])

    departure.seats_taken += people_count
    departure.save(update_fields=['seats_taken'])

    return Booking.objects.create(
        user=user,
        departure=departure,
        people_count=people_count,
        unit_price=unit_price,
        discount_code=discount,
        discount_amount=discount_amount,
        total_price=subtotal - discount_amount,
    )


@transaction.atomic
def cancel_booking(booking_id):
    booking = Booking.objects.get(pk=booking_id)
    departure = Departure.objects.select_for_update().get(pk=booking.departure_id)
    booking.refresh_from_db()

    if booking.status == Booking.Status.CANCELLED:
        raise BookingError('This booking is already cancelled.')
    if departure.date < timezone.localdate():
        raise BookingError('Bookings of past departures cannot be cancelled.')

    booking.status = Booking.Status.CANCELLED
    booking.cancelled_at = timezone.now()
    booking.save(update_fields=['status', 'cancelled_at'])

    departure.seats_taken -= booking.people_count
    departure.save(update_fields=['seats_taken'])
    return booking


def has_booked(user, tour):
    return Booking.objects.filter(
        user=user,
        departure__tour=tour,
        status=Booking.Status.CONFIRMED,
    ).exists()
