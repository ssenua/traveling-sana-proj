from django.urls import path

from . import views

app_name = 'website'

urlpatterns = [
    path('about/', views.about, name='about'),
    path('index/', views.index, name='index'),
    path('contact/', views.contact, name='contact'),
    path('test/', views.test, name='test'),
    path('sana/', views.sana, name='sana'),
    path('test_do/', views.test_do, name='test_do'),
]
