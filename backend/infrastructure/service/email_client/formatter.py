import re

def ensure_html_formatted(content: str) -> str:
    """
    Ensure the email content is proper HTML with structure, paragraphs, bullet lists,
    and clickable links preserved.
    
    If the template is already HTML containing block elements (e.g., <p>, <div>, <table>, <br>),
    it wraps it with a clean standard body if not already wrapped.
    
    If the template was written in human-readable plain/formatted text (lines with newlines,
    bullet points like '•', '-', '*', numbers '1.', paragraphs with empty lines, links),
    it converts it cleanly into styled HTML so that email clients do not collapse
    it into a single wall of text / single paragraph.
    """
    if not content:
        return ""

    has_html_blocks = bool(
        re.search(r"<(?:p|div|table|br|ul|ol|li|h[1-6]|html|body)[^>]*>", content, re.IGNORECASE)
    )

    if has_html_blocks:
        # If it doesn't have an html/body structure, wrap it with standard styling
        if not re.search(r"<body[^>]*>", content, re.IGNORECASE):
            return (
                '<!DOCTYPE html>\n<html>\n<head><meta charset="utf-8"></head>\n'
                '<body style="font-family: Arial, -apple-system, BlinkMacSystemFont, \'Segoe UI\', Roboto, Helvetica, sans-serif; font-size: 14px; line-height: 1.6; color: #1e293b; margin: 0; padding: 20px;">\n'
                f"{content}\n"
                "</body>\n</html>"
            )
        return content

    # Format plain formatted text into styled HTML
    normalized = content.replace("\r\n", "\n").replace("\r", "\n").strip()
    blocks = re.split(r"\n{2,}", normalized)
    html_blocks = []

    for block in blocks:
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue

        # Check for bullet items line-by-line within this block
        block_has_bullets = any(re.match(r"^(?:[•\-\*]|\d+[\.\)])\s+", l) for l in lines)
        if not block_has_bullets:
            paragraph_lines = []
            for line in lines:
                line_with_links = re.sub(
                    r"(https?://[^\s<]+)",
                    r'<a href="\1" target="_blank" style="color: #4f46e5; text-decoration: underline;">\1</a>',
                    line,
                )
                paragraph_lines.append(line_with_links)
            html_blocks.append('<p style="margin: 0 0 16px 0; line-height: 1.6;">' + "<br>\n".join(paragraph_lines) + "</p>")
        else:
            # Group lines into paragraphs and list sub-blocks
            current_sub_lines = []
            current_type = None  # 'text' or 'list'

            for line in lines:
                is_bullet = bool(re.match(r"^(?:[•\-\*]|\d+[\.\)])\s+", line))
                line_type = 'list' if is_bullet else 'text'

                if line_type != current_type:
                    if current_sub_lines:
                        if current_type == 'text':
                            html_blocks.append('<p style="margin: 0 0 12px 0; line-height: 1.6;">' + "<br>\n".join(current_sub_lines) + "</p>")
                        else:
                            html_blocks.append('<ul style="margin: 8px 0 16px 0; padding-left: 20px; line-height: 1.6;">\n' + "\n".join(current_sub_lines) + "\n</ul>")
                        current_sub_lines = []
                    current_type = line_type

                if is_bullet:
                    item_text = re.sub(r"^(?:[•\-\*]|\d+[\.\)])\s+", "", line)
                    item_text = re.sub(
                        r"(https?://[^\s<]+)",
                        r'<a href="\1" target="_blank" style="color: #4f46e5; text-decoration: underline;">\1</a>',
                        item_text,
                    )
                    current_sub_lines.append(f'<li style="margin-bottom: 6px;">{item_text}</li>')
                else:
                    item_text = re.sub(
                        r"(https?://[^\s<]+)",
                        r'<a href="\1" target="_blank" style="color: #4f46e5; text-decoration: underline;">\1</a>',
                        line,
                    )
                    current_sub_lines.append(item_text)

            if current_sub_lines:
                if current_type == 'text':
                    html_blocks.append('<p style="margin: 0 0 12px 0; line-height: 1.6;">' + "<br>\n".join(current_sub_lines) + "</p>")
                else:
                    html_blocks.append('<ul style="margin: 8px 0 16px 0; padding-left: 20px; line-height: 1.6;">\n' + "\n".join(current_sub_lines) + "\n</ul>")

    body_html = "\n".join(html_blocks)
    return (
        '<!DOCTYPE html>\n<html>\n<head><meta charset="utf-8"></head>\n'
        '<body style="font-family: Arial, -apple-system, BlinkMacSystemFont, \'Segoe UI\', Roboto, Helvetica, sans-serif; font-size: 14px; line-height: 1.6; color: #1e293b; margin: 0; padding: 20px;">\n'
        f"{body_html}\n"
        "</body>\n</html>"
    )
