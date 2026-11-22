from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView
from . import views

router = DefaultRouter()
router.register(r'admin/offices', views.OfficeViewSet, basename='admin-offices')
router.register(r'admin/entities', views.EntityViewSet, basename='admin-entities')
router.register(r'admin/users', views.AdminUserViewSet, basename='admin-users')
router.register(r'admin/staff-users', views.OperationsUserViewSet, basename='admin-staff-users')
router.register(r'admin/diners', views.CafeteriaDinerViewSet, basename='admin-diners')
router.register(r'admin/menu', views.StaffMenuViewSet, basename='admin-menu')
router.register(r'staff/menu', views.StaffMenuViewSet, basename='staff-menu')
router.register(r'admin/orders', views.StaffOrderViewSet, basename='admin-orders')
router.register(r'staff/orders', views.StaffOrderViewSet, basename='staff-orders')
router.register(r'admin/token-distributions', views.TokenDistributionViewSet, basename='token-distributions')
router.register(r'admin/token-presets', views.TokenAllocationPresetViewSet, basename='admin-token-presets')
router.register(r'admin/tokens/presets', views.TokenAllocationPresetViewSet, basename='admin-tokens-presets')
router.register(r'admin/monthly-schedules', views.MonthlyAllocationScheduleViewSet, basename='admin-monthly-schedules')
router.register(r'admin/password-resets', views.AdminPasswordResetViewSet, basename='admin-password-resets')
router.register(r'finance/transactions', views.FinancialTransactionViewSet, basename='finance-transactions')
router.register(r'claims', views.GroceryClaimRequestViewSet, basename='claims')


urlpatterns = [
    path('admin/users/filter-options/', views.admin_filter_options_view, name='admin_user_filter_options'),
    path('', include(router.urls)),

    # JWT Authentication endpoints
    path('auth/token/', views.CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('auth/logout/', views.jwt_logout_view, name='jwt_logout'),
    path('auth/me/', views.profile_view, name='auth_me'),

    # Backwards-compatible Auth endpoints
    path('csrf/', views.csrf_token_view, name='csrf_token'),
    path('login/', views.CustomTokenObtainPairView.as_view(), name='login'),
    path('logout/', views.jwt_logout_view, name='logout'),
    path('profile/', views.profile_view, name='profile'),
    path('update_password/', views.update_password_view, name='update_password'),
    path('password_reset/', views.reset_password_view, name='password_reset'),
    path('password_reset/request/', views.submit_password_reset_request, name='password_reset_request'),
    path('password_reset/send_link/', views.send_password_reset_link_view, name='password_reset_send_link'),
    path('password_reset/confirm/', views.confirm_password_reset_view, name='password_reset_confirm'),

    # Admin & Operational endpoints
    path('admin/dashboard/stats/', views.get_dashboard_stats, name='dashboard_stats'),
    path('admin/dashboard/orders/recent/', views.get_recent_orders, name='recent_orders'),
    path('admin/dashboard/revenue/', views.get_revenue_data, name='revenue_data'),
    path('admin/dashboard/cycle-revenue/', views.get_cycle_revenue_data, name='cycle_revenue_data'),
    path('staff-admin/dashboard/', views.staff_admin_dashboard_view, name='staff_admin_dashboard'),
    path('admin/settings/', views.canteen_settings_view, name='canteen_settings'),
    path('admin/token-top-up/', views.top_up_tokens_view, name='admin_token_top_up'),
    path('reports/audit-export/', views.audit_export_view, name='audit_export'),
    path('reports/monthly-report/', views.monthly_audit_report_view, name='monthly_audit_report'),
    path('finance/overview/', views.finance_overview_view, name='finance_overview'),
    path('finance/activities/', views.finance_activities_view, name='finance_activities'),
    
    # Token management
    path('admin/tokens/preview/', views.token_allocation_preview_view, name='token_allocation_preview'),
    path('admin/tokens/allocate-direct/', views.token_allocate_direct_view, name='token_allocate_direct'),
    path('admin/tokens/direct-schedules/', views.token_direct_schedules_view, name='token_direct_schedules'),
    path('admin/tokens/direct-schedules/<int:batch_id>/run-now/', views.token_direct_schedule_run_now_view, name='token_direct_schedule_run_now'),
    path('admin/tokens/direct-schedules/<int:batch_id>/cancel/', views.token_direct_schedule_cancel_view, name='token_direct_schedule_cancel'),
    path('admin/tokens/groups/preview/', views.token_group_preview_view, name='token_group_preview'),
    path('admin/tokens/batches/schedule-group/', views.token_group_schedule_view, name='token_group_schedule'),
    path('admin/tokens/batches/', views.token_group_batches_view, name='token_group_batches'),
    path('admin/tokens/batch/<int:batch_id>/update-group/', views.token_group_update_view, name='token_group_update'),
    path('admin/tokens/batch/<int:batch_id>/cancel-group/', views.token_group_cancel_view, name='token_group_cancel'),
    path('admin/tokens/batch-timeline/', views.batch_timeline_view, name='batch_timeline'),
    path('admin/tokens/batch-timeline/schedule/', views.batch_timeline_schedule_view, name='batch_timeline_schedule'),
    path('admin/tokens/workspace/', views.token_allocation_workspace_view, name='token_allocation_workspace'),
    path('admin/tokens/batch-timeline/create/', views.token_batch_create_view, name='token_batch_create'),
    path('admin/tokens/batch/<int:batch_id>/rules/', views.token_batch_rule_create_view, name='token_batch_rule_create'),
    path('admin/tokens/batch/<int:batch_id>/rules/<int:rule_id>/', views.token_batch_rule_delete_view, name='token_batch_rule_delete'),
    path('admin/tokens/batch/<int:batch_id>/upload-leaves/', views.token_batch_upload_leaves_view, name='token_batch_upload_leaves'),
    path('admin/tokens/batch/<int:batch_id>/execute-now/', views.token_batch_execute_now_view, name='token_batch_execute_now'),
    path('admin/tokens/workspace/initialize/', views.initialize_next_allocation_batch_view, name='token_allocation_workspace_initialize'),
    path('admin/tokens/policies/', views.token_allocation_policies_view, name='token_allocation_policies'),
    path('admin/tokens/users/<int:user_id>/top-up/', views.admin_user_top_up_view, name='admin_user_top_up'),
    path('admin/tokens/diners/<int:diner_id>/top-up/', views.admin_diner_top_up_view, name='admin_diner_top_up'),
    path('admin/tokens/report/', views.token_allocation_report_view, name='token_allocation_report'),
    path('admin/tokens/presets/summary/', views.TokenAllocationPresetViewSet.as_view({'get': 'summary'}), name='tokens_presets_summary'),
    path('admin/tokens/schedule-config/', views.token_schedule_config_view, name='token_schedule_config'),
    path('admin/tokens/assign/', views.assign_tokens, name='assign_tokens'),
    path('admin/tokens/assign-entity/', views.assign_entity_tokens, name='assign_entity_tokens'),
    path('admin/tokens/summary/', views.get_token_summary, name='token_summary'),
    path('admin/tokens/reset-approval-status/', views.get_token_reset_approval_status, name='token_reset_approval_status'),
    path('admin/tokens/approve-reset/', views.approve_token_reset, name='approve_token_reset'),
    path('admin/tokens/reject-reset/', views.reject_token_reset_view, name='reject_token_reset'),
    path('admin/tokens/schedule-next-allocation/', views.schedule_next_token_allocation, name='schedule_next_token_allocation'),
    path('admin/tokens/mode/', views.set_token_allocation_mode_view, name='set_token_allocation_mode'),
    path('admin/tokens/history/', views.get_token_allocation_history_view, name='token_allocation_history'),
    path('admin/tokens/user-transactions/<int:user_id>/', views.get_user_token_transactions, name='user_token_transactions'),
    path('admin/tokens/timeline/', views.token_allocation_timeline_view, name='token_allocation_timeline'),
    path('admin/tokens/timeline/<str:allocation_id>/', views.token_allocation_timeline_detail_view, name='token_allocation_timeline_detail'),
    path('admin/tokens/timeline/<str:allocation_id>/cancel/', views.token_allocation_timeline_cancel_view, name='token_allocation_timeline_cancel'),

    # Employee endpoints
    path('employee/menu/', views.employee_menu, name='employee_menu'),
    path('employee/order/', views.employee_place_order, name='employee_place_order'),
    path('employee/orders/', views.employee_orders, name='employee_orders'),
   
    # Guest endpoints
    path('guest/menu/', views.guest_menu, name='guest_menu'),
    path('guest/order/', views.guest_place_order, name='guest_order'),
    path('guest/orders/', views.guest_orders, name='guest_orders'),

    # Order Receipt & Cancellation endpoints
    path('orders/<int:order_id>/receipt/', views.get_order_receipt, name='order_receipt'),
    path('orders/<int:order_id>/cancel/', views.cancel_order_view, name='order_cancel'),
    path('exports/<str:export_type>/', views.role_scoped_export_view, name='role_scoped_export'),
]

