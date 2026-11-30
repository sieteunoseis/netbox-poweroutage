from netbox.api.routers import NetBoxRouter

from .views import OutageViewSet, SiteOutageViewSet, UtilityFeedViewSet

app_name = "netbox_poweroutage-api"

router = NetBoxRouter()
router.register("outages", OutageViewSet)
router.register("site-outages", SiteOutageViewSet)
router.register("feeds", UtilityFeedViewSet)

urlpatterns = router.urls
