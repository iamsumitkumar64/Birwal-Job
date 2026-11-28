import uuid
from datetime import datetime
from pydantic import BaseModel, Field

DEFAULT_OUTREACH_HTML = """<p>Dear {{ hr_name }},</p>

<p>I hope this email finds you well.</p>

<p>I noticed that <strong>{{ company_name }}</strong> is actively expanding its engineering team for the <strong>{{ role_title }}</strong> role in {{ city }}. Having worked extensively with modern full-stack architectures, I am eager to contribute to your engineering goals.</p>

<p><strong>A quick summary of what I bring to {{ company_name }}:</strong></p>
<ul>
    <li><strong>Backend & Microservices:</strong> High-throughput REST & GraphQL APIs in Node.js (Express/NestJS) and Python (FastAPI), with PostgreSQL/MongoDB optimization and message queues (Redis/RabbitMQ).</li>
    <li><strong>Frontend Engineering:</strong> Responsive, high-performance web applications with React.js, Next.js, and TypeScript.</li>
    <li><strong>System Quality:</strong> Clean Architecture, vertical-slice patterns, robust test coverage, and automated CI/CD pipelines.</li>
</ul>

<p>I have attached my updated resume for your review.{% if sender_portfolio or sender_github or sender_linkedin %} You can also explore my technical projects and background at the links below:{% endif %}</p>

{% if sender_portfolio or sender_github or sender_linkedin %}
<div style="background-color: #f8fafc; border-left: 4px solid #4f46e5; border-radius: 4px; padding: 12px 16px; margin: 18px 0; font-size: 14px;">
    {% if sender_portfolio %}<p style="margin: 4px 0;">🌐 <strong>Portfolio:</strong> <a href="{{ sender_portfolio }}" target="_blank" style="color: #4f46e5; text-decoration: none; font-weight: 500;">{{ sender_portfolio }}</a></p>{% endif %}
    {% if sender_github %}<p style="margin: 4px 0;">💻 <strong>GitHub:</strong> <a href="{{ sender_github }}" target="_blank" style="color: #4f46e5; text-decoration: none; font-weight: 500;">{{ sender_github }}</a></p>{% endif %}
    {% if sender_linkedin %}<p style="margin: 4px 0;">👔 <strong>LinkedIn:</strong> <a href="{{ sender_linkedin }}" target="_blank" style="color: #4f46e5; text-decoration: none; font-weight: 500;">{{ sender_linkedin }}</a></p>{% endif %}
</div>
{% endif %}

<p>I would welcome the opportunity to discuss how my skill set aligns with your team's upcoming milestones. Are you available for a brief 10-minute introductory call this week?</p>

<p>Thank you for your time and consideration.</p>

<p>Warm regards,<br>
<strong>{{ sender_name }}</strong><br>
Full Stack Developer (Node.js / MERN / Python)<br>
{% if sender_phone %}📞 {{ sender_phone }}<br>{% endif %}
</p>"""

class TemplateCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=150, description="Friendly template name")
    subject_template: str = Field(..., min_length=1, max_length=300, description="Subject line with Jinja placeholders")
    body_html: str = Field(..., min_length=10, description="Email body HTML with Jinja placeholders")
    body_text: str | None = None
    is_default: bool = False

class TemplateUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    subject_template: str | None = Field(default=None, min_length=1, max_length=300)
    body_html: str | None = Field(default=None, min_length=10)
    body_text: str | None = None
    is_default: bool | None = None

class TemplateResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    subject_template: str
    body_html: str
    body_text: str | None = None
    is_default: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

class TemplateListResponse(BaseModel):
    templates: list[TemplateResponse]
    total: int
