from backend.app.auth.deps import CurrentUser
from backend.app.auth.models import StaffRole, User
from backend.app.core.errors import api_error


def require_staff(*roles: StaffRole):
    """Lets in the given staff roles. Name every role: admin gets no special pass."""

    async def check(user: CurrentUser) -> User:
        if user.staff_role is None:
            raise api_error(404, "Not found")
        if user.staff_role not in roles:
            raise api_error(403, "Your role does not allow this")
        return user

    return check
