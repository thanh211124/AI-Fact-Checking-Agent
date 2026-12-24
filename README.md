# AI Fact-Checking Agent

Ứng dụng kiểm chứng văn bản và URL theo [đề tài đã thảo luận](https://chatgpt.com/share/6b2c9008-4a80-83ee-86bc-52ed7a2be179). Bản đầu dùng FastAPI, React, TypeScript, Tavily và API tương thích OpenAI Chat Completions.

## Chạy trên Windows

Đã thử với Python 3.12 và Node.js 22. Mở PowerShell tại thư mục dự án. Khi cài trên máy mới, chạy một lần các lệnh sau.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
Set-Location frontend
npm.cmd ci
npm.cmd run build
Set-Location ..
```

Khởi động ứng dụng từ thư mục gốc bằng `.\run.cmd`. Lệnh này dùng Python trong `.venv` và báo địa chỉ nếu ứng dụng đã chạy. Giữ cửa sổ terminal mở trong khi dùng. Nếu gặp `WinError 10048`, cổng 8000 đã có tiến trình sử dụng. Dừng phiên cũ bằng Ctrl+C trong terminal đã khởi động nó nếu cần chạy lại.

Bạn cũng có thể chạy trực tiếp khi cổng 8000 đang trống.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Mở [giao diện](http://127.0.0.1:8000/), [Swagger](http://127.0.0.1:8000/docs) hoặc [trạng thái](http://127.0.0.1:8000/health). Dừng bằng Ctrl+C. Khi sửa giao diện, chạy `npm.cmd run dev` trong thư mục frontend ở cửa sổ khác để xem thay đổi ngay. Build lại để cập nhật bản FastAPI phục vụ.

## Cấu hình

Mặc định `FACTCHECK_MODE=demo` chỉ kiểm tra đầu vào và trả danh sách kết quả rỗng. Chế độ này không gọi dịch vụ bên ngoài.

Để kiểm chứng thật, điền `TAVILY_API_KEY`, `LLM_API_KEY` trong `.env`, chọn `FACTCHECK_MODE=live` rồi khởi động lại backend. Mặc định dùng `gpt-4o-mini`. Có thể đổi `LLM_BASE_URL` và `LLM_MODEL` sang dịch vụ hỗ trợ Chat Completions và JSON mode. Không đưa khóa vào Git hoặc frontend.

Chế độ live có thể phát sinh chi phí. Tavily nhận URL và truy vấn tìm kiếm. Nhà cung cấp LLM nhận văn bản hoặc nội dung trích xuất, luận điểm và các đoạn dẫn chứng. Chỉ dùng dữ liệu được phép chia sẻ. Ứng dụng dùng cục bộ, chưa có xác thực hoặc giới hạn tần suất.

Hai tab giữ riêng nội dung, báo cáo, nguồn đang mở và đáp án chưa lưu trong bộ nhớ của trang. Có thể đổi tab ngay cả khi đang xử lý. Tải lại hoặc đóng trang sẽ xóa trạng thái này. Chỉnh sửa đầu vào sẽ xóa báo cáo cũ ở tab tương ứng.

Với bài viết công khai dạng `https://<wiki>.fandom.com/wiki/<tên_bài>`, hệ thống ưu tiên API MediaWiki của Fandom. Các URL khác hoặc bài Fandom không đọc được qua API sẽ dùng Tavily Extract. Nếu bước đọc thất bại hoặc không có nội dung, hệ thống có thể thực hiện thêm một lượt Tavily Search tính phí và chỉ chấp nhận kết quả khớp URL sau khi bỏ phần neo. Lỗi xác thực, quyền hoặc hạn mức của Tavily sẽ không kích hoạt tìm kiếm thêm. Giao diện ghi rõ khi dùng bản đã lập chỉ mục hoặc chỉ một đoạn trích. Nếu không lấy được nội dung, có thể dán văn bản ngay trong tab Đường dẫn. Lượt kiểm chứng này chỉ xử lý phần đã dán.

### Bài viết Facebook

Với liên kết bài viết công khai dạng `/tên-trang/posts/…`, `/groups/…/posts/…`, `/share/p/…`, `story.php` hoặc `permalink.php`, ứng dụng ưu tiên Playwright. Mỗi lượt mở Chrome ẩn trong phiên mới, không dùng cookie đăng nhập của bạn. Nếu chưa có Chrome, cài Chromium cho Playwright bằng lệnh sau.

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

Kiểm tra bước **Playwright · Đọc URL Facebook** trong Observability. Hệ thống lấy văn bản bài chính, lọc bình luận và bài gợi ý, chuyển tối đa 12.000 ký tự đầu tới AI rồi tìm bằng chứng qua Tavily. Không xử lý ảnh hoặc video đính kèm. Nếu trang yêu cầu đăng nhập, bị rút gọn hoặc không xác định được bài chính, hãy dùng ô nhập nội dung cùng tab. Không cần cung cấp mật khẩu hoặc cookie. Giao diện Facebook có thể thay đổi theo từng phiên.

Khi mất kết nối trong lúc gọi AI, ứng dụng thử lại một lần và ghi từng lần gọi trong Observability. Lần thử lại có thể phát sinh phí nếu dịch vụ đã xử lý yêu cầu đầu tiên. Nếu một luận điểm sau gặp lỗi dịch vụ, báo cáo giữ phần đã hoàn thành và liệt kê các luận điểm còn lại trong `pending`. Lượt này được đánh dấu chưa hoàn tất và loại khỏi thống kê độ chính xác.

## Luồng kiểm chứng

Gửi `POST /api/v1/check` với một trong hai dạng JSON.

```json
{"text":"Python được phát triển bởi Google vào năm 2000."}
```

```json
{"url":"https://www.python.org/doc/essays/foreword/"}
```

- `app/main.py` kiểm tra đầu vào và phục vụ giao diện đã build.
- `app/providers.py` gọi Tavily Extract, Search và mô hình ngôn ngữ.
- `app/agent.py` dùng tối đa 12.000 ký tự đầu của trang, tách tối đa 3 luận điểm và lấy tối đa 5 trích đoạn cho truy vấn ban đầu. Mỗi đoạn giới hạn 2.000 ký tự.
- `frontend/src` hiển thị từng luận điểm, nhóm nguồn, thời điểm và phạm vi tìm kiếm. Các nguồn giữ số thứ tự ban đầu sau khi nhóm để người đọc tra cứu trích dẫn.

Kết luận có thể là đúng, sai, đúng một phần, gây hiểu nhầm, chưa đủ bằng chứng hoặc không thể kiểm chứng. Khi thiếu trích đoạn hợp lệ, thiếu căn cứ bắt buộc hoặc trích dẫn sai số thứ tự, hệ thống đánh dấu riêng luận điểm đó là **Chưa đủ bằng chứng** với độ tin cậy thấp. Các nguồn tìm được vẫn hiển thị để tham khảo. Các luận điểm khác được kiểm chứng bình thường. Cần đọc lại nguồn gốc vì kiểm tra chỉ số không đảm bảo mô hình hiểu đúng nội dung. Độ tin cậy do mô hình tự đánh giá, chưa hiệu chuẩn.

### Kiểm tra nội dung nhạy cảm

Hệ thống phân loại sự kiện, phát ngôn, cáo buộc và ý kiến. Ý kiến chủ quan không được chấm đúng hay sai. Với phát ngôn, đáp án chuẩn chỉ xét ai đã nói gì. Cần đối chiếu riêng sự kiện trong lời nói. Kết luận về một luận điểm không đại diện cho toàn bài hoặc quan điểm của tác giả.

Nếu mô hình hoặc bộ từ khóa phát hiện nội dung nhạy cảm, hoặc có cáo buộc hay phát ngôn được dẫn lại, cả lượt dùng chế độ thận trọng. Với mỗi luận điểm có thể kiểm chứng, mô hình dùng trích đoạn ban đầu để soạn thêm bốn truy vấn tìm tài liệu gốc, bằng chứng phủ nhận, ý kiến phản biện và phản hồi. Mỗi truy vấn bổ sung lấy tối đa 3 kết quả. Tổng cộng có thể có 5 lượt Tavily và 17 trích đoạn trước khi loại URL trùng cho mỗi luận điểm. Một số mạng xã hội và diễn đàn được loại khỏi truy vấn tìm chứng cứ và phản biện, nhưng vẫn có thể xuất hiện ở lượt tìm phản hồi. Việc này có thể tăng chi phí và thời gian chờ.

Mở **Phạm vi tìm kiếm** để xem câu truy vấn, số kết quả, số nguồn mới hoặc lỗi dịch vụ. Truy vấn chỉ hiển thị trong báo cáo hiện tại. Lịch sử chỉ lưu số liệu. Mô hình phân loại trích đoạn theo nhóm tối đa 6 nguồn trước khi kết luận. Nếu có tối đa 6 nguồn bị bỏ sót hoặc trùng số thứ tự, hệ thống thử lại riêng các nguồn này một lần. Khi vẫn thiếu, báo cáo giữ các nhóm đã nhận diện và ghi rõ bước rà soát chưa hoàn tất. Vai trò của nguồn tùy thuộc vào nội dung trích đoạn, không phụ thuộc truy vấn tìm ra nguồn đó.

- **Đa dạng góc nhìn** đếm số nhóm có nguồn trong bốn nhóm xác nhận, phủ nhận, phản biện và phản hồi. Thông tin bổ sung được trình bày riêng. Ví dụ, một bài phê bình phương pháp bình chọn không chứng minh danh sách chưa từng được công bố. Có đủ bốn nhóm không bảo đảm các nguồn độc lập hay chính xác.
- **Độ đầy đủ bằng chứng** thể hiện kết quả áp dụng quy tắc kiểm chứng. Khi truy vấn bổ sung lỗi, báo cáo ghi rõ phạm vi chưa đầy đủ. Không tìm thấy nguồn trong phạm vi đã xét không có nghĩa là không tồn tại quan điểm khác.

- Yêu cầu ít nhất hai nguồn qua đối chiếu với câu trích khớp văn bản sau chuẩn hóa khoảng trắng và chữ hoa. Với cáo buộc và phát ngôn, ít nhất một nguồn phải là tài liệu gốc. Nếu còn mâu thuẫn hoặc không đủ căn cứ, kết quả chuyển sang chưa đủ bằng chứng.
- Loại khỏi phép đếm các lời đơn phương, nguồn không rõ, bản đăng lại và các nguồn cùng tên miền xuất bản với URL đầu vào. Ước tính bản trùng bằng tên miền, nguồn ban đầu do AI nhận diện và mức trùng cụm từ. Quy tắc có thể bỏ sót bản viết lại hoặc gộp nhầm các tài liệu độc lập.
- Giới hạn độ tin cậy ở mức trung bình cho nội dung nhạy cảm và kết luận dựa trên một nguồn. Đây là ngưỡng thiết kế của dự án. Độ tin cậy chưa được hiệu chuẩn thành xác suất. Hệ thống không tự kết luận về lập trường chính trị, tính hợp pháp của người nói hoặc mức độ thiên kiến của toàn bài.

## Theo dõi và đánh giá sau mỗi lượt

Sau khi gửi yêu cầu hợp lệ, xem **Observability** dưới kết quả để kiểm tra mã lượt, thời gian, số lần gọi dịch vụ và token do mô hình báo cáo. Mở **Chi tiết từng bước** để xem từng lệnh gọi theo luận điểm. Nếu dịch vụ trả HTTP 200 nhưng dữ liệu sai định dạng, bước xử lý vẫn có thể báo lỗi. Dấu gạch ngang ở mục token nghĩa là chưa có số liệu. Số token ghi nhận có thể thiếu nếu nhà cung cấp không trả dữ liệu.

Phần **Evals** thống kê lượt rà soát, nguồn qua đối chiếu, mâu thuẫn và điều chỉnh. Với mẫu đã gắn nhãn, giao diện hiển thị số lần kết luận Đúng trên các mẫu có đáp án Sai, số lần từ chối kết luận khớp nhãn và số dự đoán khớp theo mức tin cậy. Lịch sử cũ thiếu trường này không được tính vào từng nhóm độ tin cậy. Các bài kiểm thử đổi vai trong `tests/test_evidence.py` đánh giá quy tắc với dữ liệu giả lập. Muốn đo thiên kiến của mô hình cần bộ mẫu đối chứng có nhãn riêng.

Khi có đáp án từ nguồn đối chiếu độc lập, chọn **Đáp án chuẩn** cho từng luận điểm rồi nhấn **Lưu đánh giá** trước khi đổi nội dung hoặc tải lại trang. Để trống các luận điểm chưa rõ. Độ chính xác bằng số kết luận khớp đáp án chia cho số luận điểm có đáp án trong các lượt live hoàn tất. Thời gian trung bình tính cả các lượt live thất bại. Các lượt demo được loại khỏi thống kê.

SQLite giữ tối đa 100 lượt gần nhất trong `factcheck-runs.sqlite3` trên máy. Lịch sử gồm thông số kỹ thuật và nhãn đánh giá, không chứa nội dung nhập, URL, trích đoạn, lời giải thích hoặc khóa API. Lịch sử không thể khôi phục nội dung đã kiểm chứng. Yêu cầu sai định dạng bị từ chối trước khi chạy sẽ không có lịch sử.

- `POST /api/v1/check` trả thêm trường `run` ngay cả với lỗi dịch vụ đã xử lý.
- `GET /api/v1/runs` trả về lịch sử và thống kê tổng hợp.
- `PUT /api/v1/runs/{run_id}/evals` thay thế đáp án theo thứ tự luận điểm. Ví dụ `["true",null]` gắn nhãn đúng cho luận điểm đầu và bỏ nhãn thứ hai.

## Kiểm thử và hướng phát triển

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

Các bài kiểm thử trong `tests/test_api.py` dùng phản hồi giả lập, không cần khóa. `requirements.in` liệt kê thư viện trực tiếp và `requirements.txt` lưu phiên bản đã cài.

Bước tiếp theo theo lộ trình đề tài là bổ sung vòng lặp tìm nguồn khi thiếu bằng chứng, ngân sách dừng và lập lại kế hoạch. Các giai đoạn sau sẽ quản lý ngữ cảnh, bộ nhớ, theo dõi chi phí, đánh giá bằng bộ dữ liệu chuẩn và mở rộng đầu vào đa phương tiện.
