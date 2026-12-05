from django.urls import path

from production import report_views, views

app_name = "production"

urlpatterns = [
    path("", views.batch_list, name="batch_list"),
    path("new/", views.batch_create, name="batch_create"),
    path("<int:batch_id>/", views.batch_detail, name="batch_detail"),
    path("<int:batch_id>/edit/", views.batch_edit, name="batch_edit"),
    path("<int:batch_id>/start/", views.batch_start, name="batch_start"),
    path("<int:batch_id>/complete/", views.batch_complete, name="batch_complete"),
    path("<int:batch_id>/cancel/", views.batch_cancel, name="batch_cancel"),
    path("<int:batch_id>/delete/", views.batch_delete, name="batch_delete"),
    path("lots/", views.product_lots, name="product_lots"),

    path("recipes/", views.recipe_list, name="recipe_list"),
    path("recipes/new/", views.recipe_create, name="recipe_create"),
    path("recipes/<int:recipe_id>/edit/", views.recipe_edit, name="recipe_edit"),
    path("recipes/<int:recipe_id>/delete/", views.recipe_delete, name="recipe_delete"),

    path("warehouses/", views.warehouse_list, name="warehouse_list"),
    path("warehouses/<int:warehouse_id>/edit/", views.warehouse_edit, name="warehouse_edit"),

    path("reports/", report_views.reports, name="reports"),
]
