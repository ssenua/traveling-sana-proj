TRAVELER = 'Traveler'
AGENCY = 'Agency'
MANAGER = 'Manager'

ALL_ROLES = [TRAVELER, AGENCY, MANAGER]
SELF_SERVICE_ROLES = [TRAVELER, AGENCY]


def has_role(user, role):
    return user.is_authenticated and user.groups.filter(name=role).exists()


def is_manager(user):
    return user.is_authenticated and (user.is_superuser or has_role(user, MANAGER))


def is_agency(user):
    return has_role(user, AGENCY)
