# -*- coding: utf-8 -*-
"""
中国传媒大学 · 校园失物招领平台（实验四 · 选题④：发布 + 认领）

运行方法：
    pip install flask
    python app.py
    浏览器打开 http://127.0.0.1:5000

说明：项目内所有失物/招领信息均为教学虚构，不对应真实物品与人员。
"""
import json
import os
import re
from datetime import datetime

from flask import Flask, flash, redirect, render_template, request, url_for

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ITEMS_FILE = os.path.join(BASE_DIR, "data", "items.json")

app = Flask(__name__)
app.secret_key = "cuc-lost-found-secret"  # flash 消息需要，课堂演示用

# ---------- 常量：约定好的可选值 ----------
TYPES = {"lost": "寻物启事", "found": "失物招领"}
CATEGORIES = ["证件卡片", "电子产品", "书籍资料", "衣物饰品", "其他"]
STATUS_MAP = {"open": "待认领", "claimed": "已认领"}


# ---------- 数据读写（复用文件操作 + JSON 知识） ----------
def load_items():
    """读取 items.json；文件不存在或损坏时返回空列表，保证页面不崩。"""
    if not os.path.exists(ITEMS_FILE):
        return []
    try:
        with open(ITEMS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_items(items):
    """把列表写回 JSON 文件（ensure_ascii=False 保留中文）。"""
    os.makedirs(os.path.dirname(ITEMS_FILE), exist_ok=True)
    with open(ITEMS_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def is_valid_contact(contact):
    """联系方式：11 位手机号 或 常规邮箱。"""
    phone = re.fullmatch(r"1\d{10}", contact)
    email = re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact)
    return bool(phone or email)


def validate_publish(form):
    """服务端校验发布表单，返回 (清洗后的数据, 错误列表)。"""
    errors = []
    item = {
        "title": form.get("title", "").strip(),
        "type": form.get("type", "").strip(),
        "category": form.get("category", "").strip(),
        "place": form.get("place", "").strip(),
        "date": form.get("date", "").strip(),
        "description": form.get("description", "").strip(),
        "contact": form.get("contact", "").strip(),
    }

    if not 2 <= len(item["title"]) <= 30:
        errors.append("标题长度需在 2-30 个字符之间。")
    if item["type"] not in TYPES:
        errors.append("请选择信息类型（寻物启事 / 失物招领）。")
    if item["category"] not in CATEGORIES:
        errors.append("请选择物品分类。")
    if not item["place"]:
        errors.append("丢失 / 拾取地点不能为空。")
    try:
        datetime.strptime(item["date"], "%Y-%m-%d")
    except ValueError:
        errors.append("日期格式应为 YYYY-MM-DD，例如 2026-12-01。")
    if not 5 <= len(item["description"]) <= 200:
        errors.append("物品描述需在 5-200 个字符之间。")
    if not is_valid_contact(item["contact"]):
        errors.append("联系方式需为 11 位手机号或有效邮箱。")

    return item, errors


# ---------- 路由1：首页 = 失物/招领列表（支持筛选与搜索） ----------
@app.route("/")
def index():
    items = load_items()
    keyword = request.args.get("q", "").strip()
    type_filter = request.args.get("type", "").strip()

    shown = items
    if type_filter in TYPES:
        shown = [i for i in shown if i["type"] == type_filter]
    if keyword:
        shown = [i for i in shown
                 if keyword in i["title"] or keyword in i["place"]
                 or keyword in i["description"]]
    shown = sorted(shown, key=lambda i: i["id"], reverse=True)

    stats = {
        "total": len(items),
        "open": sum(1 for i in items if i["status"] == "open"),
        "claimed": sum(1 for i in items if i["status"] == "claimed"),
    }
    return render_template("index.html", items=shown, stats=stats,
                           keyword=keyword, type_filter=type_filter,
                           types=TYPES, status_map=STATUS_MAP)


# ---------- 路由2：发布信息（GET 显示表单 / POST 处理提交） ----------
@app.route("/publish", methods=["GET", "POST"])
def publish():
    if request.method == "POST":
        item, errors = validate_publish(request.form)
        items = load_items()

        if not errors:
            duplicate = any(
                i["type"] == item["type"] and i["title"] == item["title"]
                and i["place"] == item["place"] and i["date"] == item["date"]
                for i in items
            )
            if duplicate:
                errors.append("已存在类型、标题、地点和日期都相同的信息，请勿重复发布。")

        if errors:
            for message in errors:
                flash(message, "error")
            return render_template("publish.html", form=request.form,
                                   categories=CATEGORIES, types=TYPES), 200

        item["id"] = max((i["id"] for i in items), default=0) + 1
        item["status"] = "open"
        item["created_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        item["claimant"] = None
        items.append(item)
        save_items(items)
        flash("发布成功！信息已展示在首页，等待失主或拾取者联系。", "success")
        return redirect(url_for("detail", item_id=item["id"]))

    return render_template("publish.html", form={}, categories=CATEGORIES, types=TYPES)


# ---------- 路由3：详情页（动态路由） ----------
@app.route("/item/<int:item_id>")
def detail(item_id):
    item = next((i for i in load_items() if i["id"] == item_id), None)
    if item is None:
        return render_template("404.html"), 404
    return render_template("item.html", item=item, types=TYPES,
                           status_map=STATUS_MAP, claim_form={})


# ---------- 路由4：认领登记（POST，含表单校验） ----------
@app.route("/claim/<int:item_id>", methods=["POST"])
def claim(item_id):
    items = load_items()
    item = next((i for i in items if i["id"] == item_id), None)
    if item is None:
        return render_template("404.html"), 404

    if item["status"] == "claimed":
        flash("认领失败：该物品已被认领，如有疑问请联系发布者。", "error")
        return redirect(url_for("detail", item_id=item_id))

    name = request.form.get("name", "").strip()
    student_id = request.form.get("student_id", "").strip()
    note = request.form.get("note", "").strip()

    errors = []
    if not name:
        errors.append("认领人姓名不能为空。")
    if not re.fullmatch(r"\d{11}", student_id):
        errors.append("学号应为 11 位数字（中传学号规则）。")
    if not 4 <= len(note) <= 100:
        errors.append("认领说明需在 4-100 个字符之间，便于核实物品归属。")

    if errors:
        for message in errors:
            flash(message, "error")
        return render_template("item.html", item=item, types=TYPES,
                               status_map=STATUS_MAP, claim_form=request.form), 200

    item["status"] = "claimed"
    item["claimant"] = {
        "name": name,
        "student_id": student_id,
        "note": note,
        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    save_items(items)
    flash("认领登记成功！请携带学生证到校失物招领处核验。", "success")
    return redirect(url_for("detail", item_id=item_id))


# ---------- 路由5：JSON 接口 ----------
@app.route("/api/items")
def api_items():
    items = load_items()
    return {"code": 0, "count": len(items), "items": items}


# ---------- 自定义 404 页面 ----------
@app.errorhandler(404)
def page_not_found(error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=True)
