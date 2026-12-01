from django import forms

from website.models import Posts


class PostModelForm(forms.ModelForm):
    class Meta:
        model = Posts
        fields = '__all__'
