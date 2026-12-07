# FORK: one-click removal of a title and every play under it.
"""POST endpoint behind the "remove all history" buttons."""

from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from app import helpers
from app.fork_services_remove_history import REMOVABLE, remove_title


@login_required
@require_POST
def remove_all_history(request):
    """Remove the movie or whole show behind one of the user's tracked rows."""
    media_type = request.POST.get("media_type", "")
    instance_id = request.POST.get("instance_id", "")
    if media_type not in REMOVABLE or not instance_id.isdigit():
        raise Http404
    model = apps.get_model("app", media_type)
    owner = "related_season__user" if media_type == "episode" else "user"
    row = model.objects.filter(pk=instance_id, **{owner: request.user}).first()
    if row is None:
        raise Http404

    item = row.item
    if media_type == "season":
        item = row.related_tv.item
    elif media_type == "episode":
        item = row.related_season.related_tv.item
    title = item.title
    remove_title(request.user, item)
    messages.success(request, _("Removed %(title)s and all its history.") % {"title": title})

    redirect_response = helpers.redirect_back(request)
    if request.headers.get("HX-Request"):
        return HttpResponse(status=204, headers={"HX-Redirect": redirect_response.url})
    return redirect_response
