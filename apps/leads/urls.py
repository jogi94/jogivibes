from django.urls import path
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
    path("", LeadListView.as_view(), name="lead_list"),
    path("<int:pk>/", LeadDetailView.as_view(), name="lead_detail"),
    path("<int:pk>/delete/", LeadDeleteView.as_view(), name="lead_delete"),
    path("<int:pk>/interactions/", LeadInteractionCreateView.as_view(), name="interaction_create"),
    # Public enquiry
    path("enquiry/", PublicEnquiryView.as_view(), name="leads_enquiry"),
    path("enquiry/<int:pk>/email/", EnquiryEmailWaitingView.as_view(), name="enquiry_email_waiting"),
    path("enquiry/<int:pk>/email/status/", EnquiryEmailStatusView.as_view(), name="enquiry_email_status"),
    path("enquiry/email/confirm/<str:token>/", EnquiryEmailConfirmView.as_view(), name="confirm_email"),
    path("enquiry/<int:pk>/verify/", EnquiryPhoneVerificationView.as_view(), name="enquiry_verify"),
    path("enquiry/<int:pk>/phone/", EnquiryPhoneUpdateView.as_view(), name="enquiry_edit_phone"),
    path("enquiry/success/", PublicEnquirySuccessView.as_view(), name="enquiry_success"),
    path("<int:pk>/status/", LeadStatusUpdateView.as_view(), name="status_update"),
]
