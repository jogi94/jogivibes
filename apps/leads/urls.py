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
from apps.leads.views import (WebsiteEnquiryView, ConfirmManualAdvanceView, PaymentRequestView,
    LeadReassignmentDrawerView, LeadOfferDrawerView, LeadTransactionsDrawerView,
    LeadShareTripDrawerView, LeadStatusDrawerView, LeadInteractionDrawerView)
from django.views.generic import TemplateView


app_name = "leads"


urlpatterns = [
    path("public-enquiry/", WebsiteEnquiryView.as_view(), name="website_enquiry"),
    path("public-enquiry/received/", TemplateView.as_view(template_name="leads/website_enquiry_received.html"), name="website_enquiry_success"),
    path("payment-request/<str:token>/", PaymentRequestView.as_view(), name="payment_request"),
    path("", login_required(LeadListView.as_view()), name="lead_list"),
    path("<int:pk>/", login_required(LeadDetailView.as_view()), name="lead_detail"),
    path("<int:pk>/confirm-payment/", ConfirmManualAdvanceView.as_view(), name="confirm_manual_advance"),
    path("<int:pk>/reassign/", LeadReassignmentDrawerView.as_view(), name="lead_reassign"),
    path("<int:pk>/offer/", LeadOfferDrawerView.as_view(), name="lead_offer"),
    path("<int:pk>/transactions/", LeadTransactionsDrawerView.as_view(), name="lead_transactions"),
    path("<int:pk>/share-trip/", LeadShareTripDrawerView.as_view(), name="lead_share_trip"),
    path("<int:pk>/status-drawer/", LeadStatusDrawerView.as_view(), name="lead_status_drawer"),
    path("<int:pk>/interaction-drawer/", LeadInteractionDrawerView.as_view(), name="lead_interaction_drawer"),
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
