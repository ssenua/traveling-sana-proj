from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from . import views

app_name = 'tourism'

router = DefaultRouter()
router.register('categories', views.CategoryViewSet, basename='category')
router.register('places', views.PlaceViewSet, basename='place')
router.register('tours', views.TourViewSet, basename='tour')
router.register('departures', views.DepartureViewSet, basename='departure')
router.register('seasonal-prices', views.SeasonalPriceViewSet, basename='seasonal-price')
router.register('bookings', views.BookingViewSet, basename='booking')
router.register('discount-codes', views.DiscountCodeViewSet, basename='discount-code')
router.register('wishlist', views.WishlistViewSet, basename='wishlist')
router.register('itineraries', views.ItineraryViewSet, basename='itinerary')
router.register('itinerary-stops', views.ItineraryStopViewSet, basename='itinerary-stop')

urlpatterns = [
    path('api/auth/register/', views.RegisterView.as_view(), name='register'),
    path('api/auth/token/', obtain_auth_token, name='token'),
    path('api/reports/summary/', views.ReportSummaryView.as_view(), name='report-summary'),
    path('api/', include(router.urls)),
    path('dashboard/', views.DashboardView.as_view(), name='dashboard'),
]
