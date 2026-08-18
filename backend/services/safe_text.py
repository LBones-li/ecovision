"""动态文本安全转义工具（F-03）。

Streamlit 的 st.error / st.markdown / st.write 等组件默认按 Markdown 渲染并
转义 HTML；但用户可控文本（上传文件名、异常消息等）中的 Markdown 语法
（``**``、`` ` ``、``[x](url)`` 等）仍会被解析，造成格式注入。

``escape_text()`` 对动态文本先做 HTML 转义（``<`` ``>`` ``&``），再逐一转义
Markdown 特殊字符，使其在任意 Streamlit 文本组件中按字面显示，不解析任何格式。

用法：
    from services.safe_text import escape_text
    st.error(escape_text(f"{source_name}: {exc}"))
"""

from __future__ import annotations

import html
import re
from typing import Any

# Markdown 中具有格式语义的字符，替换时逐一加反斜杠转义，使其按字面显示。
# 注意：不含 . （路径/文件名中常见，且仅行首 "1." 形式才有列表语义）。
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-!|>~])")


def escape_text(value: Any) -> str:
    """转义 HTML 与 Markdown 特殊字符，使文本按字面显示。

    返回的字符串可用于 st.error / st.markdown / st.write 等 Markdown 组件，
    不会渲染任何 HTML 标签或 Markdown 格式。
    """
    # quote=False：文本渲染在 Markdown 文本节点而非 HTML 属性中，
    # 单双引号无需实体化，避免出现 &#x27; 之类的显示偏差。
    escaped = html.escape(str(value), quote=False)
    return _MARKDOWN_SPECIAL.sub(r"\\\1", escaped)
