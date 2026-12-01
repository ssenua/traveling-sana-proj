from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from rest_framework import serializers

from . import roles
from .filters import SORT_OPTIONS
from .models import (
    Booking,
    Category,
    Departure,
    DiscountCode,
    Itinerary,
    ItineraryStop,
    Place,
    Review,
    SeasonalPrice,
    Season,
    Tour,
    WishlistItem,
)

User = get_user_model()


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True)
    email = serializers.EmailField(required=False)
    role = serializers.ChoiceField(choices=roles.SELF_SERVICE_ROLES, default=roles.TRAVELER)

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('This username is already taken.')
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        role = validated_data.pop('role')
        user = User.objects.create_user(**validated_data)
        user.groups.add(Group.objects.get(name=role))
        return user


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name']


class PlaceSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = Place
        fields = ['id', 'name', 'city', 'category', 'category_name', 'description']


class OwnedTourValidationMixin:
    def validate_tour(self, tour):
        user = self.context['request'].user
        if not roles.is_manager(user) and tour.agency != user:
            raise serializers.ValidationError('You can only manage your own tours.')
        return tour


class DepartureSerializer(OwnedTourValidationMixin, serializers.ModelSerializer):
    remaining_seats = serializers.IntegerField(read_only=True)

    class Meta:
        model = Departure
        fields = ['id', 'tour', 'date', 'capacity', 'seats_taken', 'remaining_seats']
        read_only_fields = ['seats_taken']

    def validate_date(self, value):
        if self.instance is None and value < timezone.localdate():
            raise serializers.ValidationError('The departure date cannot be in the past.')
        return value

    def validate_capacity(self, value):
        if self.instance is not None and value < self.instance.seats_taken:
            raise serializers.ValidationError('Capacity cannot be lower than the seats already booked.')
        return value


class SeasonalPriceSerializer(OwnedTourValidationMixin, serializers.ModelSerializer):
    class Meta:
        model = SeasonalPrice
        fields = ['id', 'tour', 'start_date', 'end_date', 'price']

    def validate(self, attrs):
        start_date = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end_date = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start_date and end_date and start_date > end_date:
            raise serializers.ValidationError('The start date must not be after the end date.')
        return attrs


class TourSerializer(serializers.ModelSerializer):
    place_name = serializers.CharField(source='place.name', read_only=True)
    city = serializers.CharField(source='place.city', read_only=True)
    average_rating = serializers.FloatField(read_only=True)
    review_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Tour
        fields = [
            'id', 'title', 'description', 'place', 'place_name', 'city', 'agency',
            'base_price', 'season', 'is_approved', 'is_active',
            'average_rating', 'review_count', 'created_at',
        ]
        read_only_fields = ['agency', 'is_approved', 'created_at']
        extra_kwargs = {'is_active': {'default': True}}


class TourDetailSerializer(TourSerializer):
    departures = DepartureSerializer(many=True, read_only=True)
    seasonal_prices = SeasonalPriceSerializer(many=True, read_only=True)

    class Meta(TourSerializer.Meta):
        fields = TourSerializer.Meta.fields + ['departures', 'seasonal_prices']


class TourFilterSerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True)
    city = serializers.CharField(required=False, allow_blank=True)
    category = serializers.IntegerField(required=False)
    min_price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    max_price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    season = serializers.ChoiceField(choices=Season.choices, required=False)
    min_rating = serializers.FloatField(required=False, min_value=1, max_value=5)
    ordering = serializers.ChoiceField(choices=list(SORT_OPTIONS), required=False)


class ReviewSerializer(serializers.ModelSerializer):
    user = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = Review
        fields = ['id', 'user', 'rating', 'comment', 'created_at']


class BookingCreateSerializer(serializers.Serializer):
    departure = serializers.PrimaryKeyRelatedField(queryset=Departure.objects.all())
    people_count = serializers.IntegerField(min_value=1)
    code = serializers.CharField(required=False, allow_blank=True)


class BookingSerializer(serializers.ModelSerializer):
    tour = serializers.CharField(source='departure.tour.title', read_only=True)
    date = serializers.DateField(source='departure.date', read_only=True)
    discount_code = serializers.SlugRelatedField(slug_field='code', read_only=True)

    class Meta:
        model = Booking
        fields = [
            'id', 'tour', 'departure', 'date', 'people_count', 'unit_price',
            'discount_code', 'discount_amount', 'total_price',
            'status', 'created_at', 'cancelled_at',
        ]


class DiscountCodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DiscountCode
        fields = ['id', 'code', 'percent', 'fixed_amount', 'expires_at', 'max_uses', 'used_count', 'is_active']
        read_only_fields = ['used_count']
        extra_kwargs = {'is_active': {'default': True}}

    def validate(self, attrs):
        percent = attrs.get('percent', getattr(self.instance, 'percent', None))
        fixed_amount = attrs.get('fixed_amount', getattr(self.instance, 'fixed_amount', None))
        if (percent is None) == (fixed_amount is None):
            raise serializers.ValidationError('Set either a percent or a fixed amount, not both.')
        return attrs


class WishlistItemSerializer(serializers.ModelSerializer):
    place_name = serializers.CharField(source='place.name', read_only=True)

    class Meta:
        model = WishlistItem
        fields = ['id', 'place', 'place_name', 'added_at']

    def validate_place(self, place):
        user = self.context['request'].user
        if WishlistItem.objects.filter(user=user, place=place).exists():
            raise serializers.ValidationError('This place is already in your wishlist.')
        return place


class ItineraryStopSerializer(serializers.ModelSerializer):
    place_name = serializers.CharField(source='place.name', read_only=True)

    class Meta:
        model = ItineraryStop
        fields = ['id', 'itinerary', 'place', 'place_name', 'day', 'order', 'start_time']

    def validate_itinerary(self, itinerary):
        if itinerary.user != self.context['request'].user:
            raise serializers.ValidationError('This is not your itinerary.')
        return itinerary

    def validate_place(self, place):
        user = self.context['request'].user
        if not WishlistItem.objects.filter(user=user, place=place).exists():
            raise serializers.ValidationError('Add this place to your wishlist first.')
        return place


class ItinerarySerializer(serializers.ModelSerializer):
    stops = ItineraryStopSerializer(many=True, read_only=True)

    class Meta:
        model = Itinerary
        fields = ['id', 'title', 'stops', 'created_at']


class ReportRangeSerializer(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)

    def validate(self, attrs):
        end = attrs.get('end') or timezone.localdate()
        start = attrs.get('start') or end - timedelta(days=30)
        if start > end:
            raise serializers.ValidationError('The start date must not be after the end date.')
        return {'start': start, 'end': end}
