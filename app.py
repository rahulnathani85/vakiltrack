import os
import json
import requests
import smtplib
import gradio as gr
from datetime import date
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from groq import Groq
from twilio.rest import Client as TwilioClient

# ============================================================
# CONFIGURATION — from environment variables
# ============================================================
GMAIL_ADDRESS      = os.environ.get("GMAIL_ADDRESS", "")
GMAIL_APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "")
ECOURTS_API_KEY    = os.environ.get("ECOURTS_API_KEY", "")
GROQ_API_KEY       = os.environ.get("GROQ_API_KEY", "")
TWILIO_SID         = os.environ.get("TWILIO_SID", "")
TWILIO_TOKEN       = os.environ.get("TWILIO_TOKEN", "")
TWILIO_FROM        = "whatsapp:+14155238886"

groq_client = Groq(api_key=GROQ_API_KEY)

# ============================================================
# ECOURTS API
# ============================================================
def fetch_case_from_ecourts(cnr_number):
    url = f"https://webapi.ecourtsindia.com/api/partner/case/{cnr_number}"
    headers = {"Authorization": f"Bearer {ECOURTS_API_KEY}"}
    try:
        response = requests.get(url, headers=headers, timeout=15)
        if response.status_code == 200:
            return response.json()
        return None
    except Exception as e:
        print(f"eCourts error: {e}")
        return None

def fetch_order_pdf(cnr_number, order_filename):
    url = f"https://webapi.ecourtsindia.com/api/partner/case/{cnr_number}/order/{order_filename}"
    headers = {"Authorization": f"Bearer {ECOURTS_API_KEY}"}
    try:
        response = requests.get(url, headers=headers, timeout=15)
        if response.status_code == 200 and 'pdf' in response.headers.get('content-type', ''):
            filename = f"/tmp/order_{cnr_number}.pdf"
            with open(filename, 'wb') as f:
                f.write(response.content)
            return filename
        return None
    except Exception as e:
        print(f"PDF error: {e}")
        return None

def upload_pdf_and_get_url(pdf_filename):
    try:
        with open(pdf_filename, 'rb') as f:
            response = requests.post(
                'https://tmpfiles.org/api/v1/upload',
                files={'file': (pdf_filename, f, 'application/pdf')},
                timeout=15
            )
        if response.status_code == 200:
            data = response.json()
            original_url = data.get('data', {}).get('url', '')
            return original_url.replace('tmpfiles.org/', 'tmpfiles.org/dl/')
        return None
    except Exception as e:
        print(f"Upload error: {e}")
        return None

# ============================================================
# AI SUMMARISATION
# ============================================================
def generate_summary_with_language(case_data, language="English"):
    if language == "Marathi":
        lang_instruction = "You are a legal assistant for VakilTrack. Read the court case data and write a clear simple update for the client in MARATHI using Devanagari script. Use this format:\n- प्रकरण: [case number]\n- न्यायालय: [court name]\n- स्थिती: [what happened in one simple sentence in Marathi]\n- पुढील तारीख: [next hearing date]\n- काय करावे: [what client must do, or काहीही नाही]\nKeep it simple and short."
    elif language == "Gujarati":
        lang_instruction = "You are a legal assistant for VakilTrack. Read the court case data and write a clear simple update for the client in GUJARATI using Gujarati script. Use this format:\n- કેસ: [case number]\n- કોર્ટ: [court name]\n- સ્થિતિ: [what happened in one simple sentence in Gujarati]\n- આગળની તારીખ: [next hearing date]\n- શું કરવું: [what client must do, or કંઈ નહીં]\nKeep it simple and short."
    elif language == "Hindi":
        lang_instruction = "You are a legal assistant for VakilTrack. Read the court case data and write a clear simple update for the client in HINDI using Devanagari script. Use this format:\n- मामला: [case number]\n- न्यायालय: [court name]\n- स्थिति: [what happened in one simple sentence in Hindi]\n- अगली तारीख: [next hearing date]\n- क्या करें: [what client must do, or कुछ नहीं]\nKeep it simple and short."
    else:
        lang_instruction = "You are a legal assistant for VakilTrack. Read the court case data and write a clear simple update for the client in plain English. Use this format:\n- Case: [case number]\n- Court: [court name]\n- Status: [what happened in one sentence]\n- Next Date: [next hearing date]\n- Action Required: [what client needs to do, or None]\nKeep it short and simple."

    response = groq_client.chat.completions.create(
        model="llama-3.1-8b-instant",
        messages=[{"role": "user", "content": f"{lang_instruction}\n\nCase Data:\n{case_data}"}]
    )
    return response.choices[0].message.content

# ============================================================
# EMAIL
# ============================================================
def send_email_with_pdf(to_email, subject, body, pdf_filename=None):
    try:
        msg = MIMEMultipart()
        msg['From'] = GMAIL_ADDRESS
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'html'))
        if pdf_filename and os.path.exists(pdf_filename):
            with open(pdf_filename, 'rb') as f:
                part = MIMEBase('application', 'octet-stream')
                part.set_payload(f.read())
                encoders.encode_base64(part)
                part.add_header('Content-Disposition', 'attachment; filename="CourtOrder_VakilTrack.pdf"')
                msg.attach(part)
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
        server.send_message(msg)
        server.quit()
        return True
    except Exception as e:
        print(f"Email failed: {e}")
        return False

# ============================================================
# WHATSAPP
# ============================================================
def send_whatsapp_with_pdf_url(to_number, message, pdf_url=None):
    try:
        client = TwilioClient(TWILIO_SID, TWILIO_TOKEN)
        if pdf_url:
            client.messages.create(from_=TWILIO_FROM, to=f"whatsapp:+91{to_number}", body=message, media_url=[pdf_url])
        else:
            client.messages.create(from_=TWILIO_FROM, to=f"whatsapp:+91{to_number}", body=message)
        return True
    except Exception as e:
        print(f"WhatsApp failed: {e}")
        return False

# ============================================================
# MAIN FUNCTION
# ============================================================
def vakiltrack_full(cnr_number, client_name, client_email,
                    client_whatsapp, language, send_email_flag,
                    send_whatsapp_flag, fetch_orders_flag):

    if not cnr_number:
        return "Please enter a CNR number", "", "", ""

    print(f"Fetching case: {cnr_number}")
    raw = fetch_case_from_ecourts(cnr_number.strip())
    if not raw:
        return "Case not found. Please check the CNR number.", "", "", ""

    case         = raw["data"]["courtCaseData"]
    descriptions = raw["data"]["descriptions"]["enumLookup"]

    court_name    = descriptions.get("courtCode", {}).get(case.get("cnrCourtCode", ""), case.get("courtName", "Unknown Court"))
    petitioners   = ", ".join(case.get("petitioners", []))
    respondents   = ", ".join(case.get("respondents", []))
    judge         = ", ".join(case.get("judges", []))
    next_date     = case.get("nextHearingDate", "Not set")
    stage         = case.get("stageOfCaseRaw", "")
    case_type     = descriptions.get("caseType", {}).get(case.get("caseType", ""), "")
    order_count   = case.get("orderCount", 0)
    hearing_count = case.get("hearingCount", 0)

    hearings = case.get("historyOfCaseHearings", [])
    last_hearings_text = ""
    for h in hearings[-3:]:
        last_hearings_text += f"- {h.get('hearingDate','')} : {h.get('purposeOfListing','')} before {h.get('judge','')}\n"

    case_data_for_ai = f"""Case Number (CNR): {cnr_number}
Court: {court_name}
Case Type: {case_type}
Petitioner(s): {petitioners}
Respondent(s): {respondents}
Judge: {judge}
Current Stage: {stage}
Next Hearing Date: {next_date}
Total Hearings: {hearing_count}
Total Orders: {order_count}
Recent Hearing History:
{last_hearings_text}"""

    print("Generating AI summary...")
    ai_summary = generate_summary_with_language(case_data_for_ai, language)

    pdf_file = None
    pdf_url  = None
    if fetch_orders_flag and order_count > 0:
        print("Fetching order PDF...")
        pdf_file = fetch_order_pdf(cnr_number.strip(), f"order-{order_count}.pdf")
        if pdf_file:
            print("Uploading PDF...")
            pdf_url = upload_pdf_and_get_url(pdf_file)

    email_body = f"""<div style="font-family:Arial;max-width:600px;margin:0 auto;padding:20px;border:1px solid #e0e0e0;border-radius:8px;"><div style="background:#1A2E4A;padding:15px;border-radius:6px;margin-bottom:20px;"><h2 style="color:#C9942A;margin:0;">VakilTrack - Court Update</h2></div><p style="color:#333;">Dear <b>{client_name or "Client"}</b>,</p><table style="width:100%;border-collapse:collapse;margin:15px 0;"><tr style="background:#f5f5f5;"><td style="padding:10px;font-weight:bold;color:#1A2E4A;width:130px;">Case</td><td style="padding:10px;">{petitioners} vs {respondents}</td></tr><tr><td style="padding:10px;font-weight:bold;color:#1A2E4A;">Court</td><td style="padding:10px;">{court_name}</td></tr><tr style="background:#f5f5f5;"><td style="padding:10px;font-weight:bold;color:#1A2E4A;">Judge</td><td style="padding:10px;">{judge}</td></tr><tr><td style="padding:10px;font-weight:bold;color:#1A2E4A;">Stage</td><td style="padding:10px;">{stage}</td></tr><tr style="background:#f5f5f5;"><td style="padding:10px;font-weight:bold;color:#1A2E4A;">Next Date</td><td style="padding:10px;color:#1A6E3A;font-weight:bold;">{next_date}</td></tr></table><div style="background:#f9f9f9;border-left:4px solid #1A2E4A;padding:15px;margin:15px 0;"><p style="font-weight:bold;color:#1A2E4A;margin:0 0 8px;">Summary:</p><p style="color:#333;font-size:13px;white-space:pre-line;">{ai_summary}</p></div><p style="color:#888;font-size:12px;margin-top:20px;border-top:1px solid #eee;padding-top:10px;">Sent by VakilTrack - vakiltrack.com</p></div>"""

    wa_message = f"""*VakilTrack Court Update*

*Case:* {petitioners} vs {respondents}
*Court:* {court_name}
*Judge:* {judge}
*Stage:* {stage}
*Next Date:* {next_date}

*Summary:*
{ai_summary}

_Sent by VakilTrack - vakiltrack.com_"""

    email_status    = "Email not sent"
    whatsapp_status = "WhatsApp not sent"

    if send_email_flag and client_email:
        print(f"Sending email to {client_email}...")
        success = send_email_with_pdf(client_email, f"Court Update - {petitioners} vs {respondents} - {next_date}", email_body, pdf_file)
        email_status = f"Email sent to {client_email}" + (" with PDF" if pdf_file else "") if success else "Email failed"

    if send_whatsapp_flag and client_whatsapp:
        print(f"Sending WhatsApp to {client_whatsapp}...")
        success = send_whatsapp_with_pdf_url(client_whatsapp, wa_message, pdf_url)
        whatsapp_status = f"WhatsApp sent to +91{client_whatsapp}" + (" with PDF" if pdf_url else "") if success else "WhatsApp failed"

    case_info = f"""Case fetched successfully!

{petitioners} VS {respondents}
Court: {court_name}
Type: {case_type}
Judge: {judge}
Next Hearing: {next_date}
Stage: {stage}
Hearings: {hearing_count} | Orders: {order_count}

{email_status}
{whatsapp_status}"""

    return case_info, ai_summary, email_status, whatsapp_status

# ============================================================
# GRADIO UI
# ============================================================
with gr.Blocks(title="VakilTrack") as app:
    gr.HTML('<div style="background:#1A2E4A;padding:20px;border-radius:8px;margin-bottom:10px;"><h1 style="color:#C9942A;margin:0;font-size:26px;">VakilTrack</h1><p style="color:#C5D5E4;margin:4px 0 0;">Automated Court Updates - WhatsApp - Email - Marathi</p></div>')

    with gr.Row():
        with gr.Column():
            gr.Markdown("### Case")
            cnr_input    = gr.Textbox(label="CNR Number", placeholder="e.g. HCBM010579642025", info="Just enter CNR - everything else auto-fills")
            language     = gr.Radio(["English", "Marathi", "Gujarati", "Hindi"], label="Summary Language", value="English")
            fetch_orders = gr.Checkbox(label="Fetch latest order copy", value=False)
            gr.Markdown("### Client")
            client_name     = gr.Textbox(label="Client Name", placeholder="e.g. Rahul Nathani")
            client_email    = gr.Textbox(label="Client Email", placeholder="rahulnathani85@gmail.com")
            client_whatsapp = gr.Textbox(label="Client WhatsApp (digits only)", placeholder="9833931354")
            gr.Markdown("### Send Via")
            send_email_cb = gr.Checkbox(label="Send Email", value=False)
            send_wa_cb    = gr.Checkbox(label="Send WhatsApp", value=False)
            submit_btn    = gr.Button("Fetch Case and Send Update", variant="primary", size="lg")

        with gr.Column():
            case_output  = gr.Textbox(label="Case Details", lines=12)
            ai_output    = gr.Textbox(label="AI Summary", lines=8)
            email_output = gr.Textbox(label="Email Status", lines=2)
            wa_output    = gr.Textbox(label="WhatsApp Status", lines=2)

    submit_btn.click(
        vakiltrack_full,
        inputs=[cnr_input, client_name, client_email, client_whatsapp,
                language, send_email_cb, send_wa_cb, fetch_orders],
        outputs=[case_output, ai_output, email_output, wa_output]
    )

app.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)))
