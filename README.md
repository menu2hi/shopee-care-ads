# GENEROS — Shopee Care Ads Workbench (Windows & macOS · Read-Only)

Công cụ Dashboard Web local độc lập giúp **tự động tải báo cáo ngày mới + phân tích & Care Ads + CSKH Giữ Đơn** cho shop **GENEROS - Thời Trang Nam** theo đúng KPI **ROAS ≥ 9.0 (ACOS ≤ 11,1%)**.

## Nguyên tắc an toàn
- **100% Chỉ đọc & Tải báo cáo (Read-Only):** Không bao giờ bấm sửa/tắt/xóa trên tài khoản Shopee Ads hay tự gửi tin nhắn cho khách.

---

## Cách dùng trên macOS (Chỉ cần cài 1 lần đầu)
> Yêu cầu: máy Mac có sẵn **Google Chrome** và **Python 3**.

1. Giải nén file **`shopee-care-ads-portable.zip`** ra thư mục bất kỳ trên Mac (vd `Documents/shopee-care-ads`).
2. **Bước 1 (chỉ làm 1 lần):** Nhấp đúp **`00_cai_dat_macos.command`** để tự cài thư viện (~30 giây).
   - *Nếu macOS chặn lần đầu ("Unidentified developer"):* Chuột phải vào file → chọn **Open (Mở)** → **Open** (hoặc chạy 1 dòng trong Terminal: `xattr -dr com.apple.quarantine ~/Documents/shopee-care-ads`).
3. **Bước 2 (chỉ làm 1 lần):** Nhấp đúp **`01_dang_nhap_shopee.command`** → đăng nhập tài khoản `generos.vn` trên Chrome vừa mở.
4. **Dùng hàng ngày:** Nhấp đúp **`start_care_ads.command`** → trình duyệt tự mở **`http://127.0.0.1:8787`**.
   - Nếu ngày hôm đó chưa có báo cáo trong `~/Documents/shopee-data`, tool **tự động tải trọn bộ PTBH + Tổng quan + các camp + Shop+** và hiển thị thanh tiến độ ngay trên Dashboard.

---

## Cách dùng trên Windows
- Nhấp đúp **`start_care_ads.bat`** (đăng nhập lại khi cần bằng **`01_dang_nhap_shopee.bat`**, cài tự mở cùng Windows bằng **`setup_startup.ps1`**).
- Thư mục dữ liệu trên Windows: `D:\hx\hx\tài liệu download từ shopee`.

---

## 9 phân hệ chính trên Dashboard
1. **📋 Checklist Care:** Danh sách việc ưu tiên theo KPI ROAS ≥ 9.0, tích lưu tiến độ.
2. **💰 Ngân Sách & Pace 300tr:** Theo dõi tiến độ 300tr/tháng (12tr/ngày), chỉnh sửa ngân sách 37tr và bảng 31 ngày (tự chia đều khi xin thêm ngân sách).
3. **🎯 Camp Sản Phẩm:** Phân tầng KPI, tách 3 rổ Khám phá · Mở rộng · Chính xác, tính CPC/CR mục tiêu về ROAS 9, nút mở thẳng từng camp trên Shopee.
4. **🚀 Scale & Hoàn Hủy:** Lọc camp ROAS ≥ 12 để scale, tách hiệu quả 24h (`Hôm nay − Hôm qua`) và cảnh báo tỷ lệ hủy/hoàn theo màu & size (`Order.all`).
5. **💬 CSKH & Giữ Đơn:** Quét đơn real-time (~15s), soạn tin chuẩn Generos (`Generos xin chào ạ`, gọi `anh`, không tên khách, không mã đơn, không từ "hủy"), gắn sẵn tên file ảnh bảng size.
6. **⛏️ Đúc Từ Khóa (Cột D):** Tự loại bỏ toàn bộ từ đã có trong camp (cả Mở rộng & Chính xác), có nút **`✓ Đã thêm`** đánh dấu thủ công và nút **`Mở camp ↗`**.
7. **🏪 Shop+ Ads:** Quét nhanh Shop+ (~15s) và cảnh báo CPC vọt / lẫn từ khóa trái mùa.
8. **📊 PTBH & Đối Chiếu:** Đối chiếu doanh số shop vs Ads và Top SP bán tự nhiên.
9. **📝 Nhật Ký Care:** Ghi nhận mốc đổi thumb, đổi bid, đổi loại camp.
