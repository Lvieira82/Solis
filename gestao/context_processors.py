def solis_permissions(request):
    user = getattr(request, "user", None)
    can_manage = bool(
        user and user.is_authenticated and (
            user.is_superuser or user.groups.filter(name__in=["Comandante", "Subcomandante"]).exists()
        )
    )
    return {"can_manage_dispensas": can_manage}
