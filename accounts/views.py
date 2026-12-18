import logging

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters

logger = logging.getLogger(__name__)

REMEMBER_ME_AGE = 1209600  # 2 weeks


def _safe_next_url(request, default_name='dashboard'):
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return reverse(default_name)


@csrf_protect
def signup_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            logger.info("New user signed up: %s", user.username)
            messages.success(request, "Account created successfully. Welcome!")
            return redirect('dashboard')
    else:
        form = UserCreationForm()

    return render(request, 'accounts/signup.html', {'form': form})


@never_cache
@csrf_protect
@sensitive_post_parameters('password')
def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    next_url = request.POST.get('next') or request.GET.get('next') or ''

    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)

            if not request.POST.get('remember_me'):
                request.session.set_expiry(0)  # browser close = logout
            else:
                request.session.set_expiry(REMEMBER_ME_AGE)

            logger.info("User logged in: %s", user.username)
            return redirect(_safe_next_url(request, 'dashboard'))

        logger.warning(
            "Failed login attempt for username=%s",
            (request.POST.get('username') or '')[:50],
        )
    else:
        form = AuthenticationForm(request)

    return render(
        request,
        'accounts/login.html',
        {'form': form, 'next': next_url},
    )


def logout_view(request):
    if request.method == 'GET':
        logger.warning(
            "Logout requested via GET; switch template to POST form for CSRF safety."
        )
    if request.user.is_authenticated:
        logger.info("User logged out: %s", request.user.username)
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect('login')