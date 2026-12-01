from django.shortcuts import redirect, render

from website.forms import PostModelForm


def index(request):
    return render(request, 'website/index.html')


def about(request):
    return render(request, 'website/about.html')


def contact(request):
    form = PostModelForm(request.POST or None)
    if form.is_valid():
        form.save()
        return redirect('website:contact')
    return render(request, 'website/contact.html', {'form': form})


# scratch pages I used while learning Django
def test(request):
    form = PostModelForm(request.POST or None)
    if form.is_valid():
        form.save()
        return redirect('website:test')
    return render(request, 'website/test.html', {'form': form})


def sana(request):
    return render(request, 'website/sana.html')


def test_do(request):
    return render(request, 'website/test_do.html')
