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
- `app/agent.py` dùng tối đa 12.000 ký tự đầu của trang đầu vào và tách tối đa 3 luận điểm. Với mỗi luận điểm, Agent yêu cầu Tavily trả tối đa 10 kết quả đầu cùng nội dung trang nếu có.
- `frontend/src` hiển thị từng luận điểm, nhóm nguồn, thời điểm và phạm vi tìm kiếm. Các nguồn giữ số thứ tự ban đầu sau khi nhóm để người đọc tra cứu trích dẫn.

Kết luận có thể là đúng, sai, đúng một phần, gây hiểu nhầm, chưa đủ bằng chứng hoặc không thể kiểm chứng. Khi thiếu trích đoạn hợp lệ, thiếu căn cứ bắt buộc hoặc trích dẫn sai số thứ tự, hệ thống đánh dấu riêng luận điểm đó là **Chưa đủ bằng chứng** với độ tin cậy thấp. Các nguồn tìm được vẫn hiển thị để tham khảo. Các luận điểm khác được kiểm chứng bình thường. Cần đọc lại nguồn gốc vì kiểm tra chỉ số không đảm bảo mô hình hiểu đúng nội dung. Độ tin cậy do mô hình tự đánh giá, chưa hiệu chuẩn.

### Vì sao chọn nguồn này?

Ví dụ với “Bác Hồ ra đi tìm đường cứu nước”, Agent được hướng dẫn tách hành trình khỏi mục đích. Sổ tàu có thể đối chiếu hành trình. Để đánh giá động cơ cần tìm thêm lời kể, thư từ hoặc nghiên cứu dẫn tư liệu phù hợp. Mô hình có thể tách luận điểm khác nhau giữa các lượt.

Trong báo cáo, mở **Phạm vi tìm kiếm** và **Bảng xếp hạng và lý do chọn nguồn**. Agent chỉ xét tập kết quả Tavily trả về cho các truy vấn cụ thể. Không có danh sách ưu tiên cố định theo tên báo. Với luận điểm được nhận diện là động cơ, hệ thống yêu cầu hai nguồn riêng biệt, có ít nhất một tư liệu gốc, cùng dấu vết xuất xứ và bằng chứng về ý định.

| Ngân sách mỗi luận điểm | Thông thường | Nhạy cảm |
|---|---:|---:|
| Kết quả ban đầu | 10 | 10 |
| Truy vấn theo hướng khác | Tối đa 1 × 5 | Tối đa 4 × 5 |
| Số nguồn đưa vào đối chiếu lần đầu | 6 | 12 |
| Nếu chưa đủ căn cứ | Thêm tối đa 5 kết quả, xét 3 URL mới | Thêm tối đa 5 kết quả, xét 3 URL mới |

1. `app/ranking.py` bỏ URL trùng sau khi gỡ phần neo và tham số theo dõi phổ biến. Nếu có văn bản trang, bộ lọc so khớp từ khóa trên tối đa 100.000 ký tự đầu và chọn một đoạn liên tục tối đa 2.000 ký tự. Nếu đoạn tìm kiếm sát hơn, hệ thống giữ đoạn đó. Mô hình chỉ đọc đoạn đã chọn.
2. Điểm sơ tuyển gồm 60% điểm liên quan của Tavily và 40% tỷ lệ từ khóa của luận điểm xuất hiện trong tiêu đề và đoạn trích. Nếu thiếu điểm Tavily, dùng tỷ lệ từ khóa. Ưu tiên đại diện mỗi hướng tìm, rồi đến nhóm tên miền khác nhau. Bỏ đoạn trùng hệt. Các URL ngoài giới hạn vẫn được liệt kê.
3. Điểm ưu tiên đối chiếu gồm chuyên môn (25), bằng chứng trực tiếp (25), liên quan (20), độc lập ước tính (15), phù hợp thời kỳ (10) và xuất xứ (5). Đây là trọng số thử nghiệm. Điểm không phải xác suất đúng. Hệ thống kiểm tra trích dẫn khớp văn bản và yêu cầu dấu vết xuất xứ riêng khi nhận diện tài liệu gốc. Việc phân loại chuyên môn, động cơ, thời kỳ và xuất xứ còn phụ thuộc mô hình.
4. Ưu tiên bản có điểm cao hơn khi các nguồn cùng nơi xuất bản, cùng xuất xứ hoặc gần trùng. Giữ ID gốc để đối chiếu. Nếu thiếu bằng chứng và chưa gặp mâu thuẫn hoặc lỗi rà soát, Agent có thể tìm bổ sung một lần, rồi đối chiếu lại cả nguồn cũ và mới. Việc lấy nội dung trang và gọi AI nhiều lượt có thể tăng độ trễ và chi phí API.

### Kiểm tra nội dung nhạy cảm

Hệ thống phân loại sự kiện, phát ngôn, cáo buộc và ý kiến. Ý kiến chủ quan không được chấm đúng hay sai. Với phát ngôn, đáp án chuẩn chỉ xét ai đã nói gì. Cần đối chiếu riêng sự kiện trong lời nói. Kết luận về một luận điểm không đại diện cho toàn bài hoặc quan điểm của tác giả.

Nếu mô hình hoặc bộ từ khóa phát hiện nội dung nhạy cảm, hoặc có cáo buộc hay phát ngôn được dẫn lại, cả lượt dùng chế độ thận trọng. Mô hình dùng trích đoạn ban đầu để soạn thêm bốn truy vấn tìm tài liệu gốc, bằng chứng phủ nhận, ý kiến phản biện và phản hồi. Một số mạng xã hội và diễn đàn được loại khỏi truy vấn tìm chứng cứ và phản biện, nhưng vẫn có thể xuất hiện ở lượt tìm phản hồi.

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

Các hướng phát triển tiếp theo gồm hiệu chuẩn trọng số bằng bộ dữ liệu có đáp án chuẩn, theo dõi chi phí và mở rộng đầu vào đa phương tiện.
