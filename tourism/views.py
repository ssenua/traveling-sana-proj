from django.contrib.auth.mixins import UserPassesTestMixin
from django.views.generic import TemplateView
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from rest_framework.views import APIView

from . import roles, services
from .filters import filter_tours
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
    Tour,
    WishlistItem,
)
from .permissions import (
    IsAgencyOrManager,
    IsAgencyOrManagerOrReadOnly,
    IsManager,
    IsManagerOrReadOnly,
    IsOwnerAgencyOrManager,
)
from .reports import build_report
from .serializers import (
    BookingCreateSerializer,
    BookingSerializer,
    CategorySerializer,
    DepartureSerializer,
    DiscountCodeSerializer,
    ItinerarySerializer,
    ItineraryStopSerializer,
    PlaceSerializer,
    RegisterSerializer,
    ReportRangeSerializer,
    ReviewSerializer,
    SeasonalPriceSerializer,
    TourDetailSerializer,
    TourFilterSerializer,
    TourSerializer,
    WishlistItemSerializer,
)

NO_DELETE_METHODS = ['get', 'post', 'put', 'patch', 'head', 'options']


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token = Token.objects.create(user=user)
        data = {
            'id': user.id,
            'username': user.username,
            'role': serializer.validated_data['role'],
            'token': token.key,
        }
        return Response(data, status=status.HTTP_201_CREATED)


class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [IsManagerOrReadOnly]
    http_method_names = NO_DELETE_METHODS


class PlaceViewSet(viewsets.ModelViewSet):
    queryset = Place.objects.select_related('category')
    serializer_class = PlaceSerializer
    permission_classes = [IsAgencyOrManagerOrReadOnly]
    http_method_names = NO_DELETE_METHODS


class TourViewSet(viewsets.ModelViewSet):
    def get_queryset(self):
        tours = Tour.objects.visible_to(self.request.user).with_rating().select_related('place')
        if self.action == 'retrieve':
            tours = tours.prefetch_related('departures', 'seasonal_prices')
        return tours

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return TourDetailSerializer
        if self.action == 'reviews':
            return ReviewSerializer
        return TourSerializer

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [AllowAny()]
        if self.action == 'reviews':
            return [IsAuthenticatedOrReadOnly()]
        if self.action == 'approve':
            return [IsManager()]
        return [IsAgencyOrManager(), IsOwnerAgencyOrManager()]

    def list(self, request, *args, **kwargs):
        filters = TourFilterSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        tours = filter_tours(self.get_queryset(), filters.validated_data)
        page = self.paginate_queryset(tours)
        serializer = self.get_serializer(page, many=True)
        return self.get_paginated_response(serializer.data)

    def perform_create(self, serializer):
        serializer.save(agency=self.request.user)

    def destroy(self, request, *args, **kwargs):
        tour = self.get_object()
        tour.is_active = False
        tour.save(update_fields=['is_active'])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        tour = self.get_object()
        tour.is_approved = True
        tour.save(update_fields=['is_approved'])
        return Response(TourSerializer(tour).data)

    @action(detail=True, methods=['get', 'post'])
    def reviews(self, request, pk=None):
        tour = self.get_object()

        if request.method == 'GET':
            page = self.paginate_queryset(tour.reviews.select_related('user'))
            return self.get_paginated_response(ReviewSerializer(page, many=True).data)

        if not services.has_booked(request.user, tour):
            raise PermissionDenied('Only travelers who booked this tour can review it.')
        if Review.objects.filter(user=request.user, tour=tour).exists():
            raise ValidationError({'detail': 'You have already reviewed this tour.'})

        serializer = ReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(user=request.user, tour=tour)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class DepartureViewSet(viewsets.ModelViewSet):
    serializer_class = DepartureSerializer

    def get_queryset(self):
        visible_tours = Tour.objects.visible_to(self.request.user)
        departures = Departure.objects.filter(tour__in=visible_tours).select_related('tour')
        tour_id = self.request.query_params.get('tour')
        if tour_id:
            departures = departures.filter(tour_id=tour_id)
        return departures

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [AllowAny()]
        return [IsAgencyOrManager(), IsOwnerAgencyOrManager()]

    def perform_destroy(self, instance):
        if instance.bookings.exists():
            raise ValidationError({'detail': 'A departure that has bookings cannot be deleted.'})
        instance.delete()


class SeasonalPriceViewSet(viewsets.ModelViewSet):
    serializer_class = SeasonalPriceSerializer

    def get_queryset(self):
        visible_tours = Tour.objects.visible_to(self.request.user)
        prices = SeasonalPrice.objects.filter(tour__in=visible_tours).select_related('tour')
        tour_id = self.request.query_params.get('tour')
        if tour_id:
            prices = prices.filter(tour_id=tour_id)
        return prices

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [AllowAny()]
        return [IsAgencyOrManager(), IsOwnerAgencyOrManager()]


class BookingViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = BookingSerializer

    def get_queryset(self):
        return Booking.objects.filter(user=self.request.user).select_related('departure__tour', 'discount_code')

    def get_permissions(self):
        if self.action == 'received':
            return [IsAgencyOrManager()]
        return [IsAuthenticated()]

    def create(self, request):
        serializer = BookingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            booking = services.create_booking(
                user=request.user,
                departure_id=data['departure'].pk,
                people_count=data['people_count'],
                code=data.get('code'),
            )
        except services.BookingError as error:
            raise ValidationError({'detail': str(error)})
        return Response(BookingSerializer(booking).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        booking = self.get_object()
        try:
            booking = services.cancel_booking(booking.pk)
        except services.BookingError as error:
            raise ValidationError({'detail': str(error)})
        return Response(BookingSerializer(booking).data)

    @action(detail=False, methods=['get'])
    def received(self, request):
        bookings = Booking.objects.select_related('departure__tour', 'discount_code')
        if not roles.is_manager(request.user):
            bookings = bookings.filter(departure__tour__agency=request.user)
        page = self.paginate_queryset(bookings)
        return self.get_paginated_response(BookingSerializer(page, many=True).data)


class DiscountCodeViewSet(viewsets.ModelViewSet):
    queryset = DiscountCode.objects.all()
    serializer_class = DiscountCodeSerializer
    permission_classes = [IsManager]


class WishlistViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = WishlistItemSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return WishlistItem.objects.filter(user=self.request.user).select_related('place')

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class ItineraryViewSet(viewsets.ModelViewSet):
    serializer_class = ItinerarySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Itinerary.objects.filter(user=self.request.user).prefetch_related('stops__place')

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class ItineraryStopViewSet(viewsets.ModelViewSet):
    serializer_class = ItineraryStopSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        stops = ItineraryStop.objects.filter(itinerary__user=self.request.user).select_related('place')
        itinerary_id = self.request.query_params.get('itinerary')
        if itinerary_id:
            stops = stops.filter(itinerary_id=itinerary_id)
        return stops


class ReportSummaryView(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        serializer = ReportRangeSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response(build_report(**serializer.validated_data))


class ManagerRequiredMixin(UserPassesTestMixin):
    def test_func(self):
        return roles.is_manager(self.request.user)


class DashboardView(ManagerRequiredMixin, TemplateView):
    template_name = 'tourism/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        serializer = ReportRangeSerializer(data=self.request.GET)
        if serializer.is_valid():
            context['report'] = build_report(**serializer.validated_data)
        else:
            context['errors'] = serializer.errors
        return context
