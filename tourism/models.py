from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count, F, Q
from django.db.models.functions import Round
from django.utils import timezone

from . import roles

User = settings.AUTH_USER_MODEL


class Season(models.TextChoices):
    SPRING = 'spring', 'Spring'
    SUMMER = 'summer', 'Summer'
    AUTUMN = 'autumn', 'Autumn'
    WINTER = 'winter', 'Winter'
    ALL = 'all', 'All seasons'


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        verbose_name_plural = 'categories'
        ordering = ['name']

    def __str__(self):
        return self.name


class Place(models.Model):
    name = models.CharField(max_length=200)
    city = models.CharField(max_length=100, db_index=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='places')
    description = models.TextField(blank=True)
    wishlisted_by = models.ManyToManyField(User, through='WishlistItem', related_name='wishlist_places', blank=True)

    class Meta:
        ordering = ['city', 'name']

    def __str__(self):
        return f'{self.name} ({self.city})'


class TourQuerySet(models.QuerySet):
    def with_rating(self):
        return self.annotate(
            average_rating=Round(Avg('reviews__rating'), 1),
            review_count=Count('reviews'),
        )

    def visible_to(self, user):
        if roles.is_manager(user):
            return self
        public = Q(is_approved=True, is_active=True)
        if roles.is_agency(user):
            return self.filter(public | Q(agency=user))
        return self.filter(public)


class Tour(models.Model):
    agency = models.ForeignKey(User, on_delete=models.PROTECT, related_name='tours')
    place = models.ForeignKey(Place, on_delete=models.PROTECT, related_name='tours')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    base_price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0'))])
    season = models.CharField(max_length=10, choices=Season.choices, default=Season.ALL)
    is_approved = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TourQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['base_price']),
            models.Index(fields=['season']),
        ]

    def __str__(self):
        return self.title

    def price_for(self, date):
        seasonal_price = self.seasonal_prices.filter(start_date__lte=date, end_date__gte=date).first()
        return seasonal_price.price if seasonal_price else self.base_price


class SeasonalPrice(models.Model):
    tour = models.ForeignKey(Tour, on_delete=models.CASCADE, related_name='seasonal_prices')
    start_date = models.DateField()
    end_date = models.DateField()
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0'))])

    class Meta:
        ordering = ['start_date']
        constraints = [
            models.CheckConstraint(condition=Q(start_date__lte=F('end_date')), name='seasonal_price_valid_range'),
        ]

    def __str__(self):
        return f'{self.tour} {self.start_date} to {self.end_date}'

    @property
    def agency(self):
        return self.tour.agency


class Departure(models.Model):
    tour = models.ForeignKey(Tour, on_delete=models.CASCADE, related_name='departures')
    date = models.DateField()
    capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    seats_taken = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['date']
        constraints = [
            models.UniqueConstraint(fields=['tour', 'date'], name='unique_departure_per_tour_date'),
            models.CheckConstraint(condition=Q(seats_taken__lte=F('capacity')), name='seats_within_capacity'),
        ]

    def __str__(self):
        return f'{self.tour} on {self.date}'

    @property
    def remaining_seats(self):
        return self.capacity - self.seats_taken

    @property
    def agency(self):
        return self.tour.agency


class DiscountCode(models.Model):
    code = models.CharField(max_length=50, unique=True)
    percent = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    fixed_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal('0.01'))]
    )
    expires_at = models.DateTimeField()
    max_uses = models.PositiveIntegerField()
    used_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(percent__isnull=False, fixed_amount__isnull=True)
                    | Q(percent__isnull=True, fixed_amount__isnull=False)
                ),
                name='discount_percent_or_fixed',
                violation_error_message='Set either a percent or a fixed amount, not both.',
            ),
        ]

    def __str__(self):
        return self.code

    def is_usable(self):
        return self.is_active and self.expires_at > timezone.now() and self.used_count < self.max_uses

    def discount_for(self, amount):
        if self.percent is not None:
            discount = (amount * self.percent / 100).quantize(Decimal('0.01'))
        else:
            discount = self.fixed_amount
        return min(discount, amount)


class Booking(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = 'confirmed', 'Confirmed'
        CANCELLED = 'cancelled', 'Cancelled'

    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='bookings')
    departure = models.ForeignKey(Departure, on_delete=models.PROTECT, related_name='bookings')
    people_count = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    discount_code = models.ForeignKey(DiscountCode, null=True, blank=True, on_delete=models.SET_NULL)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    total_price = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CONFIRMED)
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['created_at'])]

    def __str__(self):
        return f'{self.user} - {self.departure} x{self.people_count}'


class Review(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reviews')
    tour = models.ForeignKey(Tour, on_delete=models.CASCADE, related_name='reviews')
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'tour')
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user} rated {self.tour} {self.rating}'


class WishlistItem(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='wishlist_items')
    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name='wishlist_items')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'place')
        ordering = ['-added_at']

    def __str__(self):
        return f'{self.user} wants {self.place}'


class Itinerary(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='itineraries')
    title = models.CharField(max_length=200)
    places = models.ManyToManyField(Place, through='ItineraryStop', related_name='itineraries')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'itineraries'

    def __str__(self):
        return self.title


class ItineraryStop(models.Model):
    itinerary = models.ForeignKey(Itinerary, on_delete=models.CASCADE, related_name='stops')
    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name='stops')
    day = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    order = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    start_time = models.TimeField(null=True, blank=True)

    class Meta:
        unique_together = ('itinerary', 'day', 'order')
        ordering = ['day', 'order']

    def __str__(self):
        return f'{self.itinerary} day {self.day} #{self.order}: {self.place}'
