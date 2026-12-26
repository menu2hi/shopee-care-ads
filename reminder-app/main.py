import json
import os
import re
import threading
import uuid
import winsound
from datetime import datetime, timedelta
import customtkinter as ctk
from PIL import Image, ImageDraw
import pystray

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(APP_DIR, "reminders.json")
DAYPARTING_FILE = os.path.abspath(
    os.path.join(APP_DIR, "..", "data", "dayparting_reminders.json")
)
DAYPARTING_STATE_FILE = os.path.join(APP_DIR, "dayparting_triggered.json")

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def create_tray_icon_image():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Mặt đồng hồ tròn trắng, viền xanh đậm
    draw.ellipse((4, 4, 60, 60), fill=(255, 255, 255, 255), outline=(31, 106, 165, 255), width=6)
    # Kim phút (chỉ 12 giờ) và kim giờ (chỉ 3 giờ)
    draw.line((32, 32, 32, 14), fill=(31, 106, 165, 255), width=5)
    draw.line((32, 32, 46, 32), fill=(31, 106, 165, 255), width=5)
    # Chấm tâm đồng hồ
    draw.ellipse((28, 28, 36, 36), fill=(239, 68, 68, 255))
    return img


def _extract_lsx_codes(campaign_name: str) -> list[str]:
    """Trích xuất mã lệnh sản xuất / mã SP (VD: 26371, 010126421MF, MF020126002)."""
    tokens = re.findall(r"\b(?:[A-Za-z]{1,4}\d{4,}[A-Za-z0-9]*|\d{5,}[A-Za-z0-9]*)\b", campaign_name or "")
    seen = []
    for tok in tokens:
        up = tok.upper()
        if up not in seen:
            seen.append(up)
    return seen


def _format_camp_with_lsx(campaign_name: str, max_len: int = 85) -> str:
    """Ưu tiên đưa mã LSX lên đầu & giữ nguyên tên camp đầy đủ để tìm nhanh."""
    name = (campaign_name or "").strip()
    codes = _extract_lsx_codes(name)
    if len(name) > max_len:
        short_name = name[: max_len - 25].rstrip() + " … " + name[-20:].lstrip()
    else:
        short_name = name
    if codes:
        prefix = "[" + ", ".join(codes) + "] "
        return prefix + short_name
    return short_name


class FullscreenAlert(ctk.CTkToplevel):
    def __init__(self, parent, title: str, note: str, on_snooze=None):
        super().__init__(parent)
        self.on_snooze = on_snooze
        self._flash_state = False
        self._alive = True

        self.title("NHẮC NHỞ")
        self.configure(fg_color="#111827")
        self.attributes("-fullscreen", True)
        self.attributes("-topmost", True)
        self.lift()
        self.focus_force()
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.dismiss)
        self.bind("<Escape>", lambda e: self.dismiss())

        self.container = ctk.CTkFrame(
            self,
            fg_color="#1F2937",
            corner_radius=24,
            border_width=4,
            border_color="#EF4444",
        )
        self.container.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.78, relheight=0.68)

        self.badge = ctk.CTkLabel(
            self.container,
            text="⏰ ĐẾN GIỜ NHẮC NHỞ",
            font=ctk.CTkFont(size=24, weight="bold"),
            text_color="#FCA5A5",
        )
        self.badge.pack(pady=(40, 10))

        self.time_label = ctk.CTkLabel(
            self.container,
            text=datetime.now().strftime("%H:%M:%S"),
            font=ctk.CTkFont(size=20),
            text_color="#9CA3AF",
        )
        self.time_label.pack(pady=(0, 20))

        self.title_label = ctk.CTkLabel(
            self.container,
            text=title,
            font=ctk.CTkFont(size=46, weight="bold"),
            text_color="#FFFFFF",
            wraplength=900,
        )
        self.title_label.pack(pady=(10, 16), padx=30)

        btn_frame = ctk.CTkFrame(self.container, fg_color="transparent")
        btn_frame.pack(side="bottom", pady=(12, 32))

        if note:
            note_box = ctk.CTkScrollableFrame(self.container, fg_color="transparent")
            note_box.pack(fill="both", expand=True, padx=30, pady=(0, 8))
            self.note_label = ctk.CTkLabel(
                note_box,
                text=note,
                font=ctk.CTkFont(size=18),
                text_color="#D1D5DB",
                justify="left",
                anchor="w",
                wraplength=920,
            )
            self.note_label.pack(fill="x", padx=8, pady=4)

        self.dismiss_btn = ctk.CTkButton(
            btn_frame,
            text="ĐÃ HIỂU (ĐÓNG)",
            font=ctk.CTkFont(size=20, weight="bold"),
            height=56,
            width=240,
            fg_color="#EF4444",
            hover_color="#DC2626",
            command=self.dismiss,
        )
        self.dismiss_btn.pack(side="left", padx=12)

        if self.on_snooze:
            self.snooze_btn = ctk.CTkButton(
                btn_frame,
                text="NHẮC LẠI SAU 5 PHÚT",
                font=ctk.CTkFont(size=18, weight="bold"),
                height=56,
                width=240,
                fg_color="#374151",
                hover_color="#4B5563",
                command=self.snooze,
            )
            self.snooze_btn.pack(side="left", padx=12)

        self._copy_text = f"{title}\n{note}".strip()
        self.copy_btn = ctk.CTkButton(
            btn_frame,
            text="📋 COPY NỘI DUNG",
            font=ctk.CTkFont(size=18, weight="bold"),
            height=56,
            width=210,
            fg_color="#1D4ED8",
            hover_color="#1E40AF",
            command=self.copy_content,
        )
        self.copy_btn.pack(side="left", padx=12)

        self._play_sound()
        self._pulse()

    def copy_content(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(self._copy_text)
            self.update()
            self.copy_btn.configure(text="✅ ĐÃ COPY!", fg_color="#059669")
        except Exception:
            pass

    def _play_sound(self):
        try:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass

    def _pulse(self):
        if not self._alive:
            return
        self._flash_state = not self._flash_state
        color = "#EF4444" if self._flash_state else "#F59E0B"
        self.container.configure(border_color=color)
        self.time_label.configure(text=datetime.now().strftime("%H:%M:%S"))
        self.after(700, self._pulse)

    def snooze(self):
        self._alive = False
        if self.on_snooze:
            self.on_snooze()
        self.destroy()

    def dismiss(self):
        self._alive = False
        self.destroy()


class ReminderApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Reminder App - Nhắc nhở toàn màn hình")
        self.geometry("680x560")
        self.minsize(600, 500)

        self.reminders = self._load_reminders()
        self.tray_icon = None
        self._quitting = False

        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        self._build_ui()
        self._refresh_list()
        self._start_tray()
        self._check_reminders()

    def _build_ui(self):
        header = ctk.CTkLabel(
            self,
            text="⏰ Quản lý nhắc nhở",
            font=ctk.CTkFont(size=24, weight="bold"),
        )
        header.pack(pady=(18, 10))

        form = ctk.CTkFrame(self)
        form.pack(fill="x", padx=20, pady=8)

        self.title_entry = ctk.CTkEntry(
            form, placeholder_text="Nội dung nhắc nhở (VD: Họp team, Uống nước...)", height=38
        )
        self.title_entry.pack(fill="x", padx=14, pady=(14, 8))

        self.note_entry = ctk.CTkEntry(
            form, placeholder_text="Ghi chú thêm (không bắt buộc)", height=34
        )
        self.note_entry.pack(fill="x", padx=14, pady=(0, 10))

        row = ctk.CTkFrame(form, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 14))

        now_plus_1 = datetime.now() + timedelta(minutes=1)
        self.date_entry = ctk.CTkEntry(row, width=130, placeholder_text="YYYY-MM-DD")
        self.date_entry.insert(0, now_plus_1.strftime("%Y-%m-%d"))
        self.date_entry.pack(side="left", padx=(0, 8))

        self.time_entry = ctk.CTkEntry(row, width=90, placeholder_text="HH:MM")
        self.time_entry.insert(0, now_plus_1.strftime("%H:%M"))
        self.time_entry.pack(side="left", padx=(0, 12))

        add_btn = ctk.CTkButton(row, text="+ Thêm nhắc nhở", command=self.add_reminder)
        add_btn.pack(side="left", padx=(0, 8))

        test_btn = ctk.CTkButton(
            row,
            text="Test Fullscreen",
            fg_color="#374151",
            hover_color="#4B5563",
            command=lambda: self.show_alert("Đây là nhắc nhở thử nghiệm!", "Giao diện sẽ phóng to toàn màn hình như thế này."),
        )
        test_btn.pack(side="right")

        self.status_label = ctk.CTkLabel(self, text="", text_color="#9CA3AF")
        self.status_label.pack(pady=(2, 4))

        self.list_frame = ctk.CTkScrollableFrame(self, label_text="Danh sách lịch hẹn")
        self.list_frame.pack(fill="both", expand=True, padx=20, pady=(4, 16))

    def _load_reminders(self):
        if os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    def _save_reminders(self):
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(self.reminders, f, ensure_ascii=False, indent=2)

    def add_reminder(self):
        title = self.title_entry.get().strip()
        note = self.note_entry.get().strip()
        date_str = self.date_entry.get().strip()
        time_str = self.time_entry.get().strip()

        if not title:
            self.status_label.configure(text="⚠️ Vui lòng nhập nội dung nhắc nhở.", text_color="#F87171")
            return

        try:
            dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        except ValueError:
            self.status_label.configure(
                text="⚠️ Sai định dạng ngày/giờ (dùng YYYY-MM-DD và HH:MM).", text_color="#F87171"
            )
            return

        self.reminders.append(
            {
                "id": str(uuid.uuid4()),
                "title": title,
                "note": note,
                "datetime": dt.strftime("%Y-%m-%d %H:%M"),
                "triggered": False,
            }
        )
        self._save_reminders()
        self.title_entry.delete(0, "end")
        self.note_entry.delete(0, "end")
        self.status_label.configure(
            text=f"✅ Đã đặt nhắc nhở lúc {dt.strftime('%H:%M %d/%m/%Y')}", text_color="#34D399"
        )
        self._refresh_list()

    def delete_reminder(self, reminder_id: str):
        self.reminders = [r for r in self.reminders if r["id"] != reminder_id]
        self._save_reminders()
        self._refresh_list()

    def _copy_to_clipboard(self, text: str, label: str = ""):
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()
            msg = f"📋 Đã copy: {label or text[:40]}"
            self.status_label.configure(text=msg, text_color="#38BDF8")
        except Exception:
            pass

    def _refresh_list(self):
        for widget in self.list_frame.winfo_children():
            widget.destroy()

        # Hiển thị lịch Dayparting tự động từ Shopee Care Ads (nếu có)
        if os.path.exists(DAYPARTING_FILE):
            try:
                with open(DAYPARTING_FILE, "r", encoding="utf-8") as f:
                    dp_items = json.load(f)
                if isinstance(dp_items, list) and dp_items:
                    grouped = {}
                    for m in dp_items:
                        if isinstance(m, dict) and m.get("time"):
                            grouped.setdefault(m["time"], []).append(m)
                    if grouped:
                        ctk.CTkLabel(
                            self.list_frame,
                            text=f"⚡ Lịch Dayparting Care Ads ({len(dp_items)} nhịp · tự động)",
                            text_color="#38BDF8",
                            font=ctk.CTkFont(size=13, weight="bold"),
                            anchor="w",
                        ).pack(fill="x", padx=6, pady=(6, 2))
                        for t in sorted(grouped.keys()):
                            camps = grouped[t]
                            card = ctk.CTkFrame(self.list_frame, fg_color="#1E293B")
                            card.pack(fill="x", pady=4, padx=4)
                            ctk.CTkLabel(
                                card,
                                text=f"⏰ [{t} hằng ngày] ({len(camps)} camp)",
                                justify="left",
                                anchor="w",
                                font=ctk.CTkFont(size=12, weight="bold"),
                                text_color="#93C5FD",
                            ).pack(fill="x", padx=12, pady=(6, 2))
                            for c in camps:
                                full_name = str(c.get("campaign_name", ""))
                                codes = _extract_lsx_codes(full_name)
                                copy_val = codes[0] if codes else full_name
                                rec_k = int(c.get("recommended_budget_vnd", 0) or 0) // 1000
                                row = ctk.CTkFrame(card, fg_color="transparent")
                                row.pack(fill="x", padx=10, pady=2)
                                ctk.CTkLabel(
                                    row,
                                    text=f"• {_format_camp_with_lsx(full_name, max_len=78)} → {rec_k}k",
                                    justify="left",
                                    anchor="w",
                                    text_color="#E2E8F0",
                                ).pack(side="left", fill="x", expand=True, padx=(2, 6))
                                ctk.CTkButton(
                                    row,
                                    text=f"📋 {copy_val[:14]}",
                                    width=110,
                                    height=24,
                                    font=ctk.CTkFont(size=11),
                                    fg_color="#1D4ED8",
                                    hover_color="#1E40AF",
                                    command=lambda v=copy_val: self._copy_to_clipboard(v),
                                ).pack(side="right", padx=2)
            except Exception:
                pass

        sorted_items = sorted(self.reminders, key=lambda r: r["datetime"])
        if not sorted_items:
            ctk.CTkLabel(self.list_frame, text="Chưa có nhắc nhở thủ công nào.", text_color="#9CA3AF").pack(
                pady=20
            )
            return

        for item in sorted_items:
            card = ctk.CTkFrame(self.list_frame)
            card.pack(fill="x", pady=4, padx=4)

            status_icon = "✅" if item.get("triggered") else "⏳"
            info_text = f"{status_icon} [{item['datetime']}]  {item['title']}"
            if item.get("note"):
                info_text += f"\n    {item['note']}"

            lbl = ctk.CTkLabel(card, text=info_text, justify="left", anchor="w")
            lbl.pack(side="left", padx=12, pady=8, fill="x", expand=True)

            del_btn = ctk.CTkButton(
                card,
                text="Xóa",
                width=64,
                fg_color="#7F1D1D",
                hover_color="#991B1B",
                command=lambda rid=item["id"]: self.delete_reminder(rid),
            )
            del_btn.pack(side="right", padx=(4, 10), pady=8)

            copy_manual_text = f"{item['title']}" + (f"\n{item['note']}" if item.get("note") else "")
            ctk.CTkButton(
                card,
                text="📋",
                width=40,
                fg_color="#1D4ED8",
                hover_color="#1E40AF",
                command=lambda txt=copy_manual_text, t=item["title"]: self._copy_to_clipboard(txt, t[:30]),
            ).pack(side="right", padx=4, pady=8)

    def show_alert(self, title: str, note: str, reminder_id: str = None, allow_snooze: bool = False):
        def snooze():
            new_dt = (datetime.now() + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M")
            if reminder_id:
                for r in self.reminders:
                    if r["id"] == reminder_id:
                        r["datetime"] = new_dt
                        r["triggered"] = False
                        break
            else:
                self.reminders.append(
                    {
                        "id": str(uuid.uuid4()),
                        "title": title,
                        "note": note,
                        "datetime": new_dt,
                        "triggered": False,
                    }
                )
            self._save_reminders()
            self._refresh_list()

        FullscreenAlert(self, title, note, on_snooze=snooze if (reminder_id or allow_snooze) else None)

    def _check_reminders(self):
        if self._quitting:
            return
        now = datetime.now()
        changed = False
        for item in self.reminders:
            if item.get("triggered"):
                continue
            try:
                target = datetime.strptime(item["datetime"], "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            if now >= target:
                item["triggered"] = True
                changed = True
                self.show_alert(item["title"], item.get("note", ""), reminder_id=item["id"])

        if changed:
            self._save_reminders()
            self._refresh_list()

        self._check_dayparting_reminders(now)
        self.after(1000, self._check_reminders)

    def _check_dayparting_reminders(self, now: datetime):
        if not os.path.exists(DAYPARTING_FILE):
            return
        hhmm = now.strftime("%H:%M")
        today_key = f"{now.strftime('%Y-%m-%d')}|{hhmm}"
        if not hasattr(self, "_dayparting_triggered"):
            self._dayparting_triggered = set()
            if os.path.exists(DAYPARTING_STATE_FILE):
                try:
                    with open(DAYPARTING_STATE_FILE, "r", encoding="utf-8") as f:
                        self._dayparting_triggered = set(json.load(f))
                except Exception:
                    pass
        if today_key in self._dayparting_triggered:
            return
        try:
            with open(DAYPARTING_FILE, "r", encoding="utf-8") as f:
                items = json.load(f)
        except Exception:
            return
        if not isinstance(items, list):
            return
        matches = [m for m in items if isinstance(m, dict) and m.get("time") == hhmm]
        if not matches:
            return
        self._dayparting_triggered.add(today_key)
        try:
            with open(DAYPARTING_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(sorted(self._dayparting_triggered)[-100:], f, ensure_ascii=False)
        except Exception:
            pass
        lines = []
        for m in matches:
            shop = m.get("shop_name", "")
            cname = _format_camp_with_lsx(str(m.get("campaign_name", "")), max_len=110)
            cid = m.get("campaign_id", "")
            rec = int(m.get("recommended_budget_vnd", 0) or 0)
            spent = int(m.get("spent_today_vnd", 0) or 0)
            note = m.get("note", "")
            lines.append(f"• [{shop}] {cname} (ID: {cid})\n  → Đề xuất: {rec:,}đ/ngày (đã tiêu {spent:,}đ)\n  {note}")
        self.show_alert(f"⏰ Dayparting {hhmm} ({len(matches)} camp)", "\n\n".join(lines), allow_snooze=True)

    def _start_tray(self):
        menu = pystray.Menu(
            pystray.MenuItem("Mở ứng dụng", lambda: self.after(0, self.show_window), default=True),
            pystray.MenuItem("Thoát", lambda: self.after(0, self.quit_app)),
        )
        self.tray_icon = pystray.Icon("reminder_app", create_tray_icon_image(), "Reminder App", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def hide_to_tray(self):
        self.withdraw()

    def show_window(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def quit_app(self):
        self._quitting = True
        if self.tray_icon:
            self.tray_icon.stop()
        self.destroy()


if __name__ == "__main__":
    app = ReminderApp()
    app.mainloop()

