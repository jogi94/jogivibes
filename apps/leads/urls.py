from django.urls import path
from apps.leads import views
from django.contrib.auth.decorators import login_required
from apps.leads.views import (LeadListView, LeadDetailView,
                              LeadContactVerificationView,
                              LeadDeleteView,
                              EnquiryPhoneVerificationView,
                              EnquiryPhoneUpdateView,
                              PublicEnquirySuccessView,
                              EnquiryEmailWaitingView, EnquiryEmailStatusView,
                              EnquiryEmailConfirmView,
                              LeadInteractionCreateView,
                              LeadStatusUpdateView)
from apps.leads.views import (WebsiteEnquiryView, WebsiteEnquiryReceivedView,
    ConfirmManualAdvanceView, PaymentRequestView,
    LeadReassignmentDrawerView, LeadOfferDrawerView, LeadTransactionsDrawerView,
    LeadShareTripDrawerView, LeadStatusDrawerView, LeadInteractionDrawerView, LeadInteractionHistoryDrawerView, LeadNotesDrawerView)
from django.views.generic import TemplateView
from apps.leads.payment_views import BalancePaymentView, PaymentProofReadView, PaymentProofDownloadView


app_name = "leads"


urlpatterns = [
    path("create-enquiry-link/", views.CreateEnquiryLinkView.as_view(), name="create_enquiry_link"),
    path("public-enquiry/", WebsiteEnquiryView.as_view(), name="website_enquiry"),
    path("public-enquiry/received/", WebsiteEnquiryReceivedView.as_view(), name="website_enquiry_success"),
    path("payment-request/<str:token>/", PaymentRequestView.as_view(), name="payment_request"),
    path("", login_required(LeadListView.as_view()), name="lead_list"),
    path("<int:pk>/", login_required(LeadDetailView.as_view()), name="lead_detail"),
    path("<int:pk>/change-phone/", views.LeadPhoneChangeView.as_view(), name="lead_change_phone"),
    path("<int:pk>/verify-contact/", LeadContactVerificationView.as_view(), name="lead_contact_verify"),
    path("<int:pk>/confirm-payment/", ConfirmManualAdvanceView.as_view(), name="confirm_manual_advance"),
    path("<int:pk>/booking/<int:booking_id>/balance/", BalancePaymentView.as_view(), name="balance_payment"),
    path("<int:pk>/read-payment-image/", PaymentProofReadView.as_view(), name="read_payment_image"),
    path("<int:pk>/payment/<int:payment_id>/proof/", PaymentProofDownloadView.as_view(), name="payment_proof"),
    path("<int:pk>/reassign/", LeadReassignmentDrawerView.as_view(), name="lead_reassign"),
    path("<int:pk>/offer/", LeadOfferDrawerView.as_view(), name="lead_offer"),
    path("<int:pk>/transactions/", LeadTransactionsDrawerView.as_view(), name="lead_transactions"),
    path("<int:pk>/share-trip/", LeadShareTripDrawerView.as_view(), name="lead_share_trip"),
    path("<int:pk>/status-drawer/", LeadStatusDrawerView.as_view(), name="lead_status_drawer"),
    path("<int:pk>/interaction-drawer/", LeadInteractionDrawerView.as_view(), name="lead_interaction_drawer"),
    path("<int:pk>/notes-drawer/", LeadNotesDrawerView.as_view(), name="lead_notes_drawer"),
    path("<int:pk>/interaction-history-drawer/", LeadInteractionHistoryDrawerView.as_view(), name="lead_interaction_history"),
    path("<int:pk>/delete/", login_required(LeadDeleteView.as_view()), name="lead_delete"),
    path("<int:pk>/interactions/", login_required(LeadInteractionCreateView.as_view()), name="interaction_create"),
    # Public enquiry
    path("enquiry/", views.legacy_enquiry, name="leads_enquiry"),
    path("enquiry/<int:pk>/email/", login_required(EnquiryEmailWaitingView.as_view()), name="enquiry_email_waiting"),
    path("enquiry/<int:pk>/email/status/", login_required(EnquiryEmailStatusView.as_view()), name="enquiry_email_status"),
    path("enquiry/email/confirm/<str:token>/", EnquiryEmailConfirmView.as_view(), name="confirm_email"),
    path("enquiry/<int:pk>/verify/", login_required(EnquiryPhoneVerificationView.as_view()), name="enquiry_verify"),
    path("enquiry/<int:pk>/phone/", login_required(EnquiryPhoneUpdateView.as_view()), name="enquiry_edit_phone"),
    path("enquiry/success/", login_required(PublicEnquirySuccessView.as_view()), name="enquiry_success"),
    path("<int:pk>/status/", login_required(LeadStatusUpdateView.as_view()), name="status_update"),
]
