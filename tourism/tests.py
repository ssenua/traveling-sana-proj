from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from . import roles
from .models import (
    Booking,
    Category,
    Departure,
    DiscountCode,
    Place,
    SeasonalPrice,
    Tour,
)

User = get_user_model()


def make_user(username, role=None):
    user = User.objects.create_user(username=username, password='pass-12345')
    if role:
        user.groups.add(Group.objects.get(name=role))
    return user


class TourismTestCase(APITestCase):
    def setUp(self):
        self.manager = make_user('manager', roles.MANAGER)
        self.agency = make_user('agency', roles.AGENCY)
        self.other_agency = make_user('other_agency', roles.AGENCY)
        self.traveler = make_user('traveler', roles.TRAVELER)
        self.other_traveler = make_user('other_traveler', roles.TRAVELER)

        self.beach = Category.objects.create(name='Beach')
        self.history = Category.objects.create(name='History')
        self.kish = Place.objects.create(name='Kish Island', city='Kish', category=self.beach)
        self.isfahan = Place.objects.create(name='Naqsh-e Jahan', city='Isfahan', category=self.history)

        self.tour = self.make_tour(self.kish, 'Kish Holiday', '100.00', season='summer')
        self.departure = Departure.objects.create(
            tour=self.tour, date=timezone.localdate() + timedelta(days=10), capacity=5
        )

    def make_tour(self, place, title, price, season='all', approved=True):
        return Tour.objects.create(
            agency=self.agency, place=place, title=title, base_price=Decimal(price),
            season=season, is_approved=approved,
        )

    def book(self, user, people=1, code=None, departure=None):
        self.client.force_authenticate(user)
        payload = {'departure': (departure or self.departure).pk, 'people_count': people}
        if code:
            payload['code'] = code
        return self.client.post(reverse('tourism:booking-list'), payload)


class BookingTests(TourismTestCase):
    def test_booking_reduces_remaining_seats(self):
        response = self.book(self.traveler, people=3)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Decimal(response.data['total_price']), Decimal('300.00'))
        self.departure.refresh_from_db()
        self.assertEqual(self.departure.remaining_seats, 2)

    def test_booking_over_capacity_is_rejected(self):
        self.book(self.traveler, people=4)
        response = self.book(self.other_traveler, people=2)
        self.assertEqual(response.status_code, 400)
        self.departure.refresh_from_db()
        self.assertEqual(self.departure.seats_taken, 4)

    def test_cancel_returns_capacity(self):
        booking_id = self.book(self.traveler, people=3).data['id']
        response = self.client.post(reverse('tourism:booking-cancel', args=[booking_id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['status'], Booking.Status.CANCELLED)
        self.departure.refresh_from_db()
        self.assertEqual(self.departure.seats_taken, 0)

    def test_cancelling_twice_is_rejected(self):
        booking_id = self.book(self.traveler).data['id']
        url = reverse('tourism:booking-cancel', args=[booking_id])
        self.client.post(url)
        self.assertEqual(self.client.post(url).status_code, 400)
        self.departure.refresh_from_db()
        self.assertEqual(self.departure.seats_taken, 0)

    def test_user_cannot_cancel_someone_elses_booking(self):
        booking_id = self.book(self.traveler).data['id']
        self.client.force_authenticate(self.other_traveler)
        response = self.client.post(reverse('tourism:booking-cancel', args=[booking_id]))
        self.assertEqual(response.status_code, 404)

    def test_unapproved_tour_cannot_be_booked(self):
        self.tour.is_approved = False
        self.tour.save()
        self.assertEqual(self.book(self.traveler).status_code, 400)

    def test_past_departure_cannot_be_booked(self):
        past = Departure.objects.create(
            tour=self.tour, date=timezone.localdate() - timedelta(days=1), capacity=5
        )
        self.assertEqual(self.book(self.traveler, departure=past).status_code, 400)

    def test_user_only_sees_own_bookings(self):
        self.book(self.traveler)
        self.book(self.other_traveler)
        self.client.force_authenticate(self.traveler)
        response = self.client.get(reverse('tourism:booking-list'))
        self.assertEqual(response.data['count'], 1)

    def test_agency_sees_bookings_of_its_own_tours_only(self):
        self.book(self.traveler)
        self.client.force_authenticate(self.agency)
        self.assertEqual(self.client.get(reverse('tourism:booking-received')).data['count'], 1)
        self.client.force_authenticate(self.other_agency)
        self.assertEqual(self.client.get(reverse('tourism:booking-received')).data['count'], 0)
        self.client.force_authenticate(self.traveler)
        self.assertEqual(self.client.get(reverse('tourism:booking-received')).status_code, 403)


class PricingTests(TourismTestCase):
    def make_code(self, **overrides):
        values = {
            'code': 'SAVE10', 'percent': 10, 'expires_at': timezone.now() + timedelta(days=5), 'max_uses': 2,
        }
        values.update(overrides)
        return DiscountCode.objects.create(**values)

    def test_percent_discount(self):
        self.make_code()
        response = self.book(self.traveler, people=2, code='save10')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Decimal(response.data['discount_amount']), Decimal('20.00'))
        self.assertEqual(Decimal(response.data['total_price']), Decimal('180.00'))

    def test_fixed_discount_never_exceeds_price(self):
        self.make_code(code='BIG', percent=None, fixed_amount=Decimal('500'))
        response = self.book(self.traveler, people=1, code='BIG')
        self.assertEqual(Decimal(response.data['total_price']), Decimal('0.00'))

    def test_expired_code_is_rejected(self):
        self.make_code(expires_at=timezone.now() - timedelta(days=1))
        self.assertEqual(self.book(self.traveler, code='SAVE10').status_code, 400)

    def test_usage_limit_is_enforced(self):
        self.make_code(max_uses=1)
        self.assertEqual(self.book(self.traveler, code='SAVE10').status_code, 201)
        self.assertEqual(self.book(self.other_traveler, code='SAVE10').status_code, 400)

    def test_failed_booking_does_not_consume_code(self):
        code = self.make_code()
        self.book(self.traveler, people=10, code='SAVE10')
        code.refresh_from_db()
        self.assertEqual(code.used_count, 0)

    def test_seasonal_price_overrides_base_price(self):
        SeasonalPrice.objects.create(
            tour=self.tour,
            start_date=self.departure.date - timedelta(days=1),
            end_date=self.departure.date + timedelta(days=1),
            price=Decimal('150.00'),
        )
        response = self.book(self.traveler, people=2)
        self.assertEqual(Decimal(response.data['unit_price']), Decimal('150.00'))
        self.assertEqual(Decimal(response.data['total_price']), Decimal('300.00'))

    def test_discount_code_needs_exactly_one_value(self):
        self.client.force_authenticate(self.manager)
        response = self.client.post(reverse('tourism:discount-code-list'), {
            'code': 'BAD', 'percent': 10, 'fixed_amount': '5.00',
            'expires_at': (timezone.now() + timedelta(days=1)).isoformat(), 'max_uses': 5,
        })
        self.assertEqual(response.status_code, 400)

    def test_only_manager_manages_discount_codes(self):
        self.client.force_authenticate(self.agency)
        self.assertEqual(self.client.get(reverse('tourism:discount-code-list')).status_code, 403)


class ReviewTests(TourismTestCase):
    def post_review(self, user, rating=5):
        self.client.force_authenticate(user)
        return self.client.post(reverse('tourism:tour-reviews', args=[self.tour.pk]), {'rating': rating, 'comment': 'Nice'})

    def test_only_travelers_who_booked_can_review(self):
        self.assertEqual(self.post_review(self.traveler).status_code, 403)

    def test_cancelled_booking_does_not_allow_review(self):
        booking_id = self.book(self.traveler).data['id']
        self.client.post(reverse('tourism:booking-cancel', args=[booking_id]))
        self.assertEqual(self.post_review(self.traveler).status_code, 403)

    def test_one_review_per_user(self):
        self.book(self.traveler)
        self.assertEqual(self.post_review(self.traveler).status_code, 201)
        self.assertEqual(self.post_review(self.traveler).status_code, 400)

    def test_rating_must_be_between_one_and_five(self):
        self.book(self.traveler)
        self.assertEqual(self.post_review(self.traveler, rating=6).status_code, 400)

    def test_average_rating_is_aggregated(self):
        self.book(self.traveler)
        self.book(self.other_traveler)
        self.post_review(self.traveler, rating=5)
        self.post_review(self.other_traveler, rating=2)
        response = self.client.get(reverse('tourism:tour-detail', args=[self.tour.pk]))
        self.assertEqual(response.data['average_rating'], 3.5)
        self.assertEqual(response.data['review_count'], 2)

    def test_anonymous_cannot_post_review(self):
        self.client.force_authenticate(None)
        response = self.client.post(reverse('tourism:tour-reviews', args=[self.tour.pk]), {'rating': 5})
        self.assertEqual(response.status_code, 401)


class SearchAndFilterTests(TourismTestCase):
    def setUp(self):
        super().setUp()
        self.isfahan_tour = self.make_tour(self.isfahan, 'Isfahan Classic', '300.00', season='all')
        self.winter_tour = self.make_tour(self.isfahan, 'Winter Walk', '50.00', season='winter')
        self.hidden_tour = self.make_tour(self.kish, 'Draft Tour', '10.00', approved=False)

    def titles(self, **params):
        response = self.client.get(reverse('tourism:tour-list'), params)
        self.assertEqual(response.status_code, 200)
        return [tour['title'] for tour in response.data['results']]

    def test_unapproved_tours_are_hidden(self):
        self.assertNotIn('Draft Tour', self.titles())

    def test_filter_by_city_and_category(self):
        self.assertEqual(set(self.titles(city='isfahan')), {'Isfahan Classic', 'Winter Walk'})
        self.assertEqual(self.titles(category=self.beach.pk), ['Kish Holiday'])

    def test_filter_by_price_range(self):
        self.assertEqual(self.titles(min_price=60, max_price=200), ['Kish Holiday'])

    def test_season_filter_includes_all_season_tours(self):
        self.assertEqual(set(self.titles(season='winter')), {'Isfahan Classic', 'Winter Walk'})

    def test_search_text(self):
        self.assertEqual(self.titles(search='holiday'), ['Kish Holiday'])

    def test_min_rating_and_ordering(self):
        self.book(self.traveler)
        self.client.post(reverse('tourism:tour-reviews', args=[self.tour.pk]), {'rating': 4})
        self.client.force_authenticate(None)
        self.assertEqual(self.titles(min_rating=4), ['Kish Holiday'])
        self.assertEqual(self.titles(ordering='price'), ['Winter Walk', 'Kish Holiday', 'Isfahan Classic'])
        self.assertEqual(self.titles(ordering='-price')[0], 'Isfahan Classic')

    def test_pagination(self):
        response = self.client.get(reverse('tourism:tour-list'), {'ordering': 'price'})
        self.assertEqual(response.data['count'], 3)
        self.assertIn('next', response.data)

    def test_invalid_filter_value_is_rejected(self):
        response = self.client.get(reverse('tourism:tour-list'), {'ordering': 'nonsense'})
        self.assertEqual(response.status_code, 400)


class RoleTests(TourismTestCase):
    payload = None

    def setUp(self):
        super().setUp()
        self.payload = {'place': self.kish.pk, 'title': 'New Tour', 'base_price': '80.00', 'season': 'spring'}

    def test_traveler_cannot_create_tour(self):
        self.client.force_authenticate(self.traveler)
        response = self.client.post(reverse('tourism:tour-list'), self.payload)
        self.assertEqual(response.status_code, 403)

    def test_agency_tour_needs_manager_approval(self):
        self.client.force_authenticate(self.agency)
        response = self.client.post(reverse('tourism:tour-list'), {**self.payload, 'is_approved': True})
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data['is_approved'])
        tour_id = response.data['id']

        self.client.force_authenticate(self.traveler)
        self.assertEqual(self.client.get(reverse('tourism:tour-detail', args=[tour_id])).status_code, 404)

        self.client.force_authenticate(self.agency)
        self.assertEqual(self.client.post(reverse('tourism:tour-approve', args=[tour_id])).status_code, 403)

        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(reverse('tourism:tour-approve', args=[tour_id])).status_code, 200)

        self.client.force_authenticate(self.traveler)
        self.assertEqual(self.client.get(reverse('tourism:tour-detail', args=[tour_id])).status_code, 200)

    def test_agency_cannot_edit_another_agencys_tour(self):
        self.client.force_authenticate(self.other_agency)
        response = self.client.patch(reverse('tourism:tour-detail', args=[self.tour.pk]), {'title': 'Hacked'})
        self.assertEqual(response.status_code, 403)

    def test_agency_can_edit_own_tour(self):
        self.client.force_authenticate(self.agency)
        response = self.client.patch(reverse('tourism:tour-detail', args=[self.tour.pk]), {'title': 'Renamed'})
        self.assertEqual(response.status_code, 200)

    def test_agency_cannot_add_departure_to_another_agencys_tour(self):
        self.client.force_authenticate(self.other_agency)
        response = self.client.post(reverse('tourism:departure-list'), {
            'tour': self.tour.pk, 'date': str(timezone.localdate() + timedelta(days=30)), 'capacity': 10,
        })
        self.assertEqual(response.status_code, 400)

    def test_agency_can_add_departure_to_own_tour(self):
        self.client.force_authenticate(self.agency)
        response = self.client.post(reverse('tourism:departure-list'), {
            'tour': self.tour.pk, 'date': str(timezone.localdate() + timedelta(days=30)), 'capacity': 10,
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['remaining_seats'], 10)

    def test_capacity_cannot_drop_below_booked_seats(self):
        self.book(self.traveler, people=4)
        self.client.force_authenticate(self.agency)
        response = self.client.patch(reverse('tourism:departure-detail', args=[self.departure.pk]), {'capacity': 2})
        self.assertEqual(response.status_code, 400)

    def test_departure_with_bookings_cannot_be_deleted(self):
        self.book(self.traveler)
        self.client.force_authenticate(self.agency)
        response = self.client.delete(reverse('tourism:departure-detail', args=[self.departure.pk]))
        self.assertEqual(response.status_code, 400)

    def test_deleting_a_tour_only_deactivates_it(self):
        self.client.force_authenticate(self.agency)
        response = self.client.delete(reverse('tourism:tour-detail', args=[self.tour.pk]))
        self.assertEqual(response.status_code, 204)
        self.tour.refresh_from_db()
        self.assertFalse(self.tour.is_active)

    def test_only_manager_creates_categories(self):
        self.client.force_authenticate(self.agency)
        self.assertEqual(self.client.post(reverse('tourism:category-list'), {'name': 'Desert'}).status_code, 403)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(reverse('tourism:category-list'), {'name': 'Desert'}).status_code, 201)


class AuthTests(APITestCase):
    def test_register_login_and_use_token(self):
        response = self.client.post(reverse('tourism:register'), {
            'username': 'newuser', 'password': 'a-strong-pass-77', 'role': 'Agency',
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['role'], 'Agency')
        self.assertTrue(User.objects.get(username='newuser').groups.filter(name='Agency').exists())

        login = self.client.post(reverse('tourism:token'), {'username': 'newuser', 'password': 'a-strong-pass-77'})
        self.assertEqual(login.status_code, 200)

        self.client.credentials(HTTP_AUTHORIZATION=f"Token {login.data['token']}")
        self.assertEqual(self.client.get(reverse('tourism:booking-list')).status_code, 200)

    def test_cannot_self_register_as_manager(self):
        response = self.client.post(reverse('tourism:register'), {
            'username': 'sneaky', 'password': 'a-strong-pass-77', 'role': 'Manager',
        })
        self.assertEqual(response.status_code, 400)

    def test_weak_password_is_rejected(self):
        response = self.client.post(reverse('tourism:register'), {'username': 'weak', 'password': '123'})
        self.assertEqual(response.status_code, 400)


class WishlistAndItineraryTests(TourismTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.traveler)

    def add_to_wishlist(self, place):
        return self.client.post(reverse('tourism:wishlist-list'), {'place': place.pk})

    def create_itinerary(self):
        return self.client.post(reverse('tourism:itinerary-list'), {'title': 'Summer trip'}).data['id']

    def add_stop(self, itinerary_id, place, day=1, order=1, start_time='09:00'):
        return self.client.post(reverse('tourism:itinerary-stop-list'), {
            'itinerary': itinerary_id, 'place': place.pk, 'day': day, 'order': order, 'start_time': start_time,
        })

    def test_wishlist_add_list_remove(self):
        item_id = self.add_to_wishlist(self.kish).data['id']
        self.assertEqual(self.add_to_wishlist(self.kish).status_code, 400)
        self.assertEqual(self.client.get(reverse('tourism:wishlist-list')).data['count'], 1)
        self.assertEqual(self.client.delete(reverse('tourism:wishlist-detail', args=[item_id])).status_code, 204)
        self.assertEqual(self.client.get(reverse('tourism:wishlist-list')).data['count'], 0)

    def test_wishlist_is_private(self):
        self.add_to_wishlist(self.kish)
        self.client.force_authenticate(self.other_traveler)
        self.assertEqual(self.client.get(reverse('tourism:wishlist-list')).data['count'], 0)

    def test_stop_requires_place_in_wishlist(self):
        itinerary_id = self.create_itinerary()
        self.assertEqual(self.add_stop(itinerary_id, self.kish).status_code, 400)

    def test_build_ordered_day_by_day_plan(self):
        self.add_to_wishlist(self.kish)
        self.add_to_wishlist(self.isfahan)
        itinerary_id = self.create_itinerary()
        self.assertEqual(self.add_stop(itinerary_id, self.isfahan, day=2, order=1).status_code, 201)
        self.assertEqual(self.add_stop(itinerary_id, self.kish, day=1, order=1, start_time='10:30').status_code, 201)
        self.assertEqual(self.add_stop(itinerary_id, self.kish, day=1, order=1).status_code, 400)

        response = self.client.get(reverse('tourism:itinerary-detail', args=[itinerary_id]))
        stops = [(stop['day'], stop['place_name']) for stop in response.data['stops']]
        self.assertEqual(stops, [(1, 'Kish Island'), (2, 'Naqsh-e Jahan')])

    def test_cannot_use_another_users_itinerary(self):
        itinerary_id = self.create_itinerary()
        self.client.force_authenticate(self.other_traveler)
        self.add_to_wishlist(self.kish)
        self.assertEqual(self.add_stop(itinerary_id, self.kish).status_code, 400)
        self.assertEqual(self.client.get(reverse('tourism:itinerary-detail', args=[itinerary_id])).status_code, 404)


class ReportTests(TourismTestCase):
    def setUp(self):
        super().setUp()
        self.isfahan_tour = self.make_tour(self.isfahan, 'Isfahan Classic', '200.00')
        self.isfahan_departure = Departure.objects.create(
            tour=self.isfahan_tour, date=timezone.localdate() + timedelta(days=5), capacity=10
        )
        self.book(self.traveler, people=2)
        self.book(self.other_traveler, people=1)
        self.book(self.traveler, people=1, departure=self.isfahan_departure)
        cancelled_id = self.book(self.other_traveler, people=3, departure=self.isfahan_departure).data['id']
        self.client.post(reverse('tourism:booking-cancel', args=[cancelled_id]))

    def test_report_numbers(self):
        self.client.force_authenticate(self.manager)
        data = self.client.get(reverse('tourism:report-summary')).data
        self.assertEqual(data['total_bookings'], 4)
        self.assertEqual(data['confirmed_bookings'], 3)
        self.assertEqual(data['cancelled_bookings'], 1)
        self.assertEqual(data['cancellation_rate'], 25.0)
        self.assertEqual(data['revenue'], Decimal('500.00'))
        self.assertEqual(data['top_destinations'][0]['place'], 'Kish Island')
        self.assertEqual(data['top_destinations'][0]['bookings'], 2)

    def test_report_date_range_filters_bookings(self):
        self.client.force_authenticate(self.manager)
        last_year = timezone.localdate() - timedelta(days=400)
        response = self.client.get(reverse('tourism:report-summary'), {
            'start': str(last_year), 'end': str(last_year + timedelta(days=1)),
        })
        self.assertEqual(response.data['total_bookings'], 0)
        self.assertEqual(response.data['cancellation_rate'], 0)

    def test_invalid_range_is_rejected(self):
        self.client.force_authenticate(self.manager)
        response = self.client.get(reverse('tourism:report-summary'), {'start': '2026-02-01', 'end': '2026-01-01'})
        self.assertEqual(response.status_code, 400)

    def test_report_is_manager_only(self):
        for user in (self.traveler, self.agency):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(reverse('tourism:report-summary')).status_code, 403)

    def test_dashboard_page(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(reverse('tourism:dashboard')).status_code, 302)

        self.client.force_login(self.traveler)
        self.assertEqual(self.client.get(reverse('tourism:dashboard')).status_code, 403)

        self.client.force_login(self.manager)
        response = self.client.get(reverse('tourism:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Kish Island')
