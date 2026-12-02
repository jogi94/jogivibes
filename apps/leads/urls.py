from django.urls import path
from django.contrib.auth.decorators import login_required
from apps.leads.views import (LeadListView, LeadDetailView,
                              LeadDeleteView,
                              PublicEnquiryView,
                              EnquiryPhoneVerificationView,
                              EnquiryPhoneUpdateView,
                              PublicEnquirySuccessView,
                              EnquiryEmailWaitingView, EnquiryEmailStatusView,
                              EnquiryEmailConfirmView,
                              LeadInteractionCreateView,
                              LeadStatusUpdateView)


app_name = "leads"


urlpatterns = [
    path("", login_required(LeadListView.as_view()), name="lead_list"),
    path("<int:pk>/", login_required(LeadDetailView.as_view()), name="lead_detail"),
    path("<int:pk>/delete/", login_required(LeadDeleteView.as_view()), name="lead_delete"),
    path("<int:pk>/interactions/", login_required(LeadInteractionCreateView.as_view()), name="interaction_create"),
    # Public enquiry
    path("enquiry/", login_required(PublicEnquiryView.as_view()), name="leads_enquiry"),
    path("enquiry/<int:pk>/email/", login_required(EnquiryEmailWaitingView.as_view()), name="enquiry_email_waiting"),
    path("enquiry/<int:pk>/email/status/", login_required(EnquiryEmailStatusView.as_view()), name="enquiry_email_status"),
    path("enquiry/email/confirm/<str:token>/", EnquiryEmailConfirmView.as_view(), name="confirm_email"),
    path("enquiry/<int:pk>/verify/", login_required(EnquiryPhoneVerificationView.as_view()), name="enquiry_verify"),
    path("enquiry/<int:pk>/phone/", login_required(EnquiryPhoneUpdateView.as_view()), name="enquiry_edit_phone"),
    path("enquiry/success/", login_required(PublicEnquirySuccessView.as_view()), name="enquiry_success"),
    path("<int:pk>/status/", login_required(LeadStatusUpdateView.as_view()), name="status_update"),
]
