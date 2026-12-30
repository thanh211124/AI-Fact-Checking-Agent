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

## Chuyển lịch sử và Evals sang PostgreSQL trên Windows

Mặc định ứng dụng dùng SQLite. Để dùng PostgreSQL cục bộ, tạo database
`ai_fact_checking` (UTF8) trong pgAdmin, dừng backend bằng Ctrl+C và chạy từ thư mục dự án:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\setup-postgres.cmd
.\run.cmd
```

Nhập mật khẩu của role `postgres` ở lời nhắc ẩn trong terminal. Trình thiết lập kết nối
`127.0.0.1:5432`, tạo role `factcheck_app` với mật khẩu ngẫu nhiên, dùng Alembic
để tạo schema `factcheck` và bảng `runs`, rồi sao chép lịch sử SQLite trong lần đầu.
Mật khẩu quản trị không được lưu. Giữ riêng tư tệp `.env` và các tệp tạm `.env.pg-*`
vì chúng chứa thông tin kết nối ứng dụng. Chạy lại lệnh thiết lập để áp dụng migration mới.
Lệnh dừng nếu role đã tồn tại mà thiếu cấu hình, không tự đổi mật khẩu role cũ.

Để kiểm tra trong Query Tool của database này, chạy
`SELECT count(*) FROM factcheck.runs;`. Trên giao diện, đối chiếu lịch sử sau khi
khởi động lại. Nếu cần quay về SQLite, dừng backend, sao lưu cấu hình kết nối riêng,
để trống `FACTCHECK_POSTGRES_DSN` và chạy lại. Hai kho không đồng bộ hai chiều.

Để chạy kiểm thử tích hợp, đặt `$env:TEST_PG_BIN` thành đường dẫn thư mục
`bin` của PostgreSQL rồi chạy `.\.venv\Scripts\python.exe -m pytest tests/test_postgres.py -q`.
Bài kiểm thử tạo máy chủ tạm trên cổng riêng.

## Bật đăng nhập trên PostgreSQL

Ứng dụng cục bộ vẫn mở như trước cho đến khi tạo Admin đầu tiên. Dừng mọi
backend bằng Ctrl+C. Tại thư mục dự án, chạy:

```powershell
.\setup-postgres.cmd --admin
```

Nhập mật khẩu mới cho tài khoản ứng dụng `admin` hai lần (12–128 ký tự), sau đó
nhập mật khẩu quản trị PostgreSQL để nâng cấp schema. Dùng hai mật khẩu khác nhau.
Sau khi lệnh thành công, chạy `.\run.cmd` rồi tải lại trang. Tài khoản đăng nhập
là `admin`. Chạy lại lệnh tạo Admin không đặt lại mật khẩu đã có.

- **User** kiểm chứng và xem lịch sử cá nhân.
- **Reviewer** có thể chấm đáp án cho lượt của chính mình.
- **Admin** có quyền chấm đáp án, xem 100 lượt mới nhất toàn hệ thống và tạo,
  khóa hoặc mở khóa tài khoản trong mục Quản lý tài khoản. Tên đăng nhập dài
  3–48 ký tự, bắt đầu bằng chữ thường ASCII hoặc số, cho phép thêm dấu chấm,
  gạch dưới và gạch ngang.

Mỗi tài khoản giữ tối đa 100 lượt. Các lượt cũ không có chủ sở hữu chỉ hiển thị
cho Admin. Mật khẩu ứng dụng được băm bằng Argon2. Phiên đăng nhập kéo dài 8 giờ,
đăng xuất hoặc khóa tài khoản sẽ thu hồi phiên. Khi gọi API có đăng nhập, gửi
cookie phiên và thêm header `X-FactCheck: 1` cho POST và PUT. SQLite vẫn là chế
độ cá nhân không đăng nhập. Chỉ dùng trên máy cục bộ. Chưa hỗ trợ khôi phục mật
khẩu qua email hay giới hạn yêu cầu phân tán.

### Cho phép người dùng tự đăng ký

Tài khoản mới qua email hoặc Google luôn có vai trò **User**. Admin và Reviewer
đang có vẫn dùng tên đăng nhập và mật khẩu cũ. Có thể bật từng phương thức riêng.

**Nếu đã tạo Admin**, dừng backend bằng Ctrl+C rồi chạy tại thư mục dự án:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location
.\setup-postgres.cmd
.\setup-signin.cmd
.\run.cmd
```

Với máy đã cài đủ thư viện và build bản giao diện mới, chỉ cần ba lệnh cuối.
Không thêm `--admin`. Lệnh đầu trong ba lệnh này dùng mật khẩu PostgreSQL để
nâng cấp bảng tài khoản và thêm bảng mã xác minh. Lệnh kế tiếp ghi cấu hình
vào `.env` cục bộ. Nhập `c` để cấu hình một dịch vụ hoặc Enter để giữ nguyên.
Giữ kín tệp này và không dán mật khẩu, mã xác minh hay token vào chat.

**Đăng nhập Google**

1. Trong [Google Auth Platform](https://console.cloud.google.com/auth/clients),
   chọn dự án, cấu hình tên ứng dụng và đối tượng sử dụng. Tạo OAuth client
   loại **Web application**. Nếu đang thử nghiệm, thêm người thử nghiệm theo
   yêu cầu của dự án Google.
2. Trong **Authorized JavaScript origins**, thêm `http://localhost` và
   `http://localhost:8000` cho bản chạy cục bộ. Nếu dùng Vite, thêm origin
   của Vite, thường là `http://localhost:5173`. Không thêm đường dẫn hoặc dấu
   gạch chéo ở cuối. Đăng nhập tại đúng địa chỉ đã khai báo, ví dụ
   [localhost:8000](http://localhost:8000). Phiên trên 127.0.0.1 và localhost
   được trình duyệt lưu riêng.
3. Nhập **Client ID** có đuôi `.apps.googleusercontent.com` vào trình thiết lập.
   Không nhập Client Secret. Nút Google chỉ được tải khi đã cấu hình.
   Xem [hướng dẫn Google Identity Services](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid).

Ứng dụng nhận tài khoản Gmail và Google Workspace có email đã xác minh.
Lần đăng nhập đầu tiên tạo tài khoản. Hệ thống dùng mã định danh `sub` của
Google và không tự ghép hai tài khoản trùng email. Nếu đã đăng ký bằng mật
khẩu, tiếp tục dùng phương thức ban đầu. Xem
[hướng dẫn xác minh ID token](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token).

**Đăng ký bằng email**

1. Chuẩn bị SMTP của hộp thư gửi mã. Nhập tên máy chủ, chế độ bảo mật
   (`starttls` cổng 587 hoặc `ssl` cổng 465), địa chỉ gửi, tên đăng nhập và
   mật khẩu SMTP theo nhà cung cấp. Với Gmail, nếu tài khoản hỗ trợ, bật xác
   minh hai bước và dùng [mật khẩu ứng dụng](https://support.google.com/accounts/answer/185833?hl=vi).
2. Mở **Tài khoản → Phương thức đăng nhập** bằng Admin để xem đã cấu hình hay
   chưa. Trạng thái này không xác nhận thư đã đến hay Google đã chấp nhận origin.
3. Trong cửa sổ riêng tư, chọn **Đăng ký**, nhập email mới và chọn **Gửi mã
   xác minh**. Nhập 6 chữ số trong vòng 10 phút và tạo mật khẩu 12–128 ký tự.
   Sau 5 lần nhập mã sai phải yêu cầu mã mới. Có thể gửi lại sau 60 giây.
   Nếu đã có tài khoản, dùng **Đăng nhập**. Hệ thống không gửi mã đăng ký cho
   địa chỉ đã có tài khoản.

**Kiểm thử** sau khi build trên Windows, đặt `$env:TEST_PG_BIN` như ở trên và
`$env:TEST_BROWSER='chrome'`, sau đó chạy `.\.venv\Scripts\python.exe -m pytest -q`.
Kiểm thử dùng PostgreSQL tạm, giả lập gửi thư và xác minh Google.

### Sử dụng sau khi đăng nhập

- **Kiểm chứng** giữ riêng bản nháp và kết quả ở hai tab Văn bản, Đường dẫn khi
  chuyển sang màn hình khác. Đăng xuất hoặc tải lại trang sẽ xóa nội dung tạm.
  Với báo cáo trực tuyến, chọn **In / Lưu PDF** rồi chọn đích lưu PDF của trình
  duyệt. Bản in liệt kê đường dẫn nguồn cho từng luận điểm và ẩn bảng vận hành.
- **Lịch sử** hiển thị văn bản hoặc URL của từng lượt mới sau khi đăng nhập. Tìm theo
  câu, đường dẫn hoặc luận điểm, kể cả khi gõ tiếng Việt không dấu. Mở một lượt để
  xem nhận xét, lý do, trích đoạn và liên kết gốc. Phần tham khảo thêm được tách
  khỏi nguồn dùng để kết luận. Mở lại báo cáo không gọi lại AI hay Tavily.
- **Theo dõi & đánh giá** của Reviewer và Admin có thêm bộ lọc **Chưa chấm đủ**.
  Các bộ lọc chỉ áp dụng cho danh sách. Thống kê phía trên vẫn dùng các lượt
  trực tuyến trong cửa sổ 100 lượt. Để chấm, dùng Đáp án chuẩn ngay trong kết quả
  kiểm chứng khi còn nội dung luận điểm.
- **Tài khoản** của Admin cho phép thêm, tìm, khóa và mở khóa tài khoản. Khi khóa
  cần xác nhận trước khi các phiên của tài khoản đó bị thu hồi.

## Cấu hình

Mặc định `FACTCHECK_MODE=demo` chỉ kiểm tra đầu vào và trả danh sách kết quả rỗng. Chế độ này không gọi dịch vụ bên ngoài.

Để kiểm chứng thật, điền `TAVILY_API_KEY`, `LLM_API_KEY` trong `.env`, chọn `FACTCHECK_MODE=live` rồi khởi động lại backend. Mặc định dùng `gpt-4o-mini`. Có thể đổi `LLM_BASE_URL` và `LLM_MODEL` sang dịch vụ hỗ trợ Chat Completions và JSON mode. Không đưa khóa vào Git hoặc frontend.

Chế độ live có thể phát sinh chi phí. Tavily nhận URL và truy vấn tìm kiếm. Nhà cung cấp LLM nhận văn bản hoặc nội dung trích xuất, luận điểm và các đoạn dẫn chứng. Chỉ dùng dữ liệu được phép chia sẻ. Đăng nhập chỉ bật sau khi tạo Admin trên PostgreSQL. Chưa có hạn mức gọi API kiểm chứng.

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

### Cách đọc kết quả có nội dung nhạy cảm

**Trích dẫn dùng cho kết luận** hiển thị trực tiếp đoạn trích, tên bài và đường
dẫn đã qua bước đối chiếu. **Trích đoạn cần đối chiếu thêm** có thể gồm phản hồi
hoặc ý kiến phản biện chưa đủ điều kiện tính vào kết luận. Không suy ra rằng
một bên đồng ý với phát ngôn chỉ vì họ tường thuật lại phát ngôn đó.

Trong chế độ live, hệ thống tự tính các đẳng thức số học đơn giản bằng phân số
chính xác. Ví dụ, `1 + 1 = 3` cho kết quả **Sai** và hiển thị kết quả đúng là 2.
Phép chia cho 0 được giải thích riêng.

Với câu “bài X của Y”, hệ thống kiểm tra nghệ sĩ thể hiện bản phát hành.
“Cơn Mưa Ngang Qua” có dữ liệu đối chiếu sẵn từ Apple Music. Với các bài khác,
hệ thống ưu tiên tìm theo tựa bài trên YouTube, đồng thời tra báo chí và
trang thông tin âm nhạc. Khi dữ liệu tìm kiếm cho biết kênh đã xác minh
và khớp nghệ sĩ, hệ thống có thể đối chiếu video với Hợp Âm Việt.
Chữ “Official” trong tiêu đề chưa đủ để xác nhận nguồn. Nếu chưa đủ dữ liệu,
hệ thống tìm thêm trên Apple Music, Spotify, Zing MP3 và NhacCuaTui.
Để xác định tác giả, hệ thống cần thông tin sáng tác riêng.
Khi có nhiều bản cùng tên với nghệ sĩ khác nhau, hệ thống chuyển sang đọc
bằng chứng. Câu hỏi về sáng tác hoặc hát lại được xét riêng.

Với chính trị và chủ quyền Việt Nam, hệ thống ưu tiên tìm và chọn nguồn của
cơ quan nhà nước Việt Nam, đồng thời tìm nguồn độc lập để đối chiếu.
Với câu khẳng định chủ quyền trực tiếp về Hoàng Sa hoặc Trường Sa, phần
“Lập trường của Việt Nam” nêu rõ Việt Nam khẳng định chủ quyền đối với hai
quần đảo. Hệ thống vẫn giải thích tình trạng tranh chấp và dùng nhãn
`insufficient_evidence` cho kết luận pháp lý. Việc một tổ chức có phát ngôn
hay bên nào kiểm soát một địa điểm là những câu hỏi riêng.

Với hai nhóm câu về chủ quyền hai quần đảo và nhận định gán nhãn chính trị
cho Chủ tịch Hồ Chí Minh, câu trả lời mở đầu theo chủ đề, sau đó AI giải thích
dựa trên các tư liệu chọn trước trong `app/context_notes.py`. Nếu bước này lỗi,
hệ thống dùng phần giải thích dự phòng. Từng đoạn tư liệu kèm ngày và liên kết
được hiển thị ngay dưới phần trả lời, tách khỏi nguồn tìm được trong lượt này.
Các tư liệu cần rà soát thủ công khi tình hình thay đổi. Nhãn kiểm chứng và
chi tiết đối chiếu nằm dưới câu trả lời. Báo cáo đã lưu giữ nội dung tại thời
điểm chạy. Bộ nhận dạng từ khóa chỉ bao quát một số cách diễn đạt.

Với câu có từ nhấn mạnh như “mới là”, Agent kiểm tra lại phần có thể xác minh
trước khi xếp cả câu vào nhóm ý kiến. Ví dụ về chính quyền đương nhiệm được
đối chiếu với tài liệu nhiệm kỳ, nguồn lịch sử và hồ sơ Liên Hợp Quốc. Bốn tài
liệu chọn trước chỉ dùng cho câu cụ thể về Việt Nam Cộng hòa đang điều hành
Việt Nam. Cần cập nhật khi nhiệm kỳ thay đổi. Kết quả tìm kiếm tự động được
hiển thị riêng, có thể chưa đủ bằng chứng ngay cả khi có tư liệu chọn trước.

### Các bước xử lý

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
| Truy vấn theo hướng khác | Tối đa 3 × 5 | Tối đa 5 × 5 |
| Số nguồn đưa vào đối chiếu lần đầu | 6 | 12 |
| Nếu chưa đủ căn cứ | Thêm tối đa 5 kết quả, xét 3 URL mới | Thêm tối đa 5 kết quả, xét 3 URL mới |

Với sự kiện có truy vấn bối cảnh, Agent tìm thêm phản ví dụ và kiến thức chuyên ngành. Khi có kết luận từ mô hình, một bước rà soát kiểm tra lời giải thích với đoạn trích được chọn. Nếu thiếu căn cứ, Agent có thể chọn câu từ tối đa 5 tài liệu nền và kiểm tra lại phần diễn giải. Các câu hỏi về tuyết có thể trích trực tiếp mô tả khí hậu của địa phương từ trang cơ quan nhà nước. Nguồn bối cảnh hiển thị trong báo cáo và lịch sử với `counted=false`, không tăng số bằng chứng cho kết luận. Các truy vấn bổ sung làm tăng thời gian và chi phí API. Mức độ liên quan của nguồn và việc kiểm tra diễn giải vẫn phụ thuộc mô hình.

Với sự kiện có một mốc năm rõ ràng, hệ thống tìm thêm theo tên sự kiện bỏ năm giả định. Để tự sửa mốc năm, hệ thống yêu cầu năm thay thế xuất hiện trong trích đoạn đã đối chiếu về chính sự kiện đó. Riêng câu đơn về năm Bác Hồ ra đi tìm đường cứu nước có sẵn trích đoạn từ hai bảo tàng trong `app/dates.py`. Câu nhập năm 1920 có thêm tư liệu về Đại hội Tours. Các trích đoạn lưu sẵn cần được kiểm tra lại khi trang gốc thay đổi.

1. `app/ranking.py` bỏ URL trùng sau khi gỡ phần neo và tham số theo dõi phổ biến. Nếu có văn bản trang, bộ lọc so khớp từ khóa trên tối đa 100.000 ký tự đầu và chọn một đoạn liên tục tối đa 2.000 ký tự. Nếu đoạn tìm kiếm sát hơn, hệ thống giữ đoạn đó. Mô hình chỉ đọc đoạn đã chọn.
2. Điểm sơ tuyển gồm 60% điểm liên quan của Tavily và 40% tỷ lệ từ khóa của luận điểm xuất hiện trong tiêu đề và đoạn trích. Nếu thiếu điểm Tavily, dùng tỷ lệ từ khóa. Ưu tiên đại diện mỗi hướng tìm, rồi đến nhóm tên miền khác nhau. Bỏ đoạn trùng hệt. Giao diện và bản in ẩn danh sách URL dừng ở vòng sơ tuyển.
3. Điểm ưu tiên đối chiếu gồm chuyên môn (25), bằng chứng trực tiếp (25), liên quan (20), độc lập ước tính (15), phù hợp thời kỳ (10) và xuất xứ (5). Đây là trọng số thử nghiệm. Điểm không phải xác suất đúng. Hệ thống kiểm tra trích dẫn khớp văn bản và yêu cầu dấu vết xuất xứ riêng khi nhận diện tài liệu gốc. Việc phân loại chuyên môn, động cơ, thời kỳ và xuất xứ còn phụ thuộc mô hình.
4. Ưu tiên bản có điểm cao hơn khi các nguồn cùng nơi xuất bản, cùng xuất xứ hoặc gần trùng. Giữ ID gốc để đối chiếu. Nếu thiếu bằng chứng và chưa gặp mâu thuẫn hoặc lỗi rà soát, Agent có thể tìm bổ sung một lần, rồi đối chiếu lại cả nguồn cũ và mới. Việc lấy nội dung trang và gọi AI nhiều lượt có thể tăng độ trễ và chi phí API.

### Kiểm tra nội dung nhạy cảm

Mỗi luận điểm có nhận xét và giải thích riêng trong báo cáo và lịch sử. Khi thiếu
nguồn, hệ thống nêu phần chưa xác minh được và loại tài liệu cần bổ sung.
Với tin ngắn về một người qua đời, Agent tìm thêm thông báo gia đình, đính chính
và tường thuật tại lễ tang. Để xác nhận, cần trích đoạn khớp nội dung trang từ
hai nhà xuất bản khác nhau, gồm một thông báo gia đình và một ghi nhận độc lập
tại lễ tang. Các bài dẫn cùng cáo phó chỉ tính chung một xuất xứ. Mô hình có thể
bỏ sót bằng chứng. Mốc đăng báo, ngày mất và ngày tổ chức lễ tang là các mốc riêng.

Khi đầu vào chỉ gồm tên người và cụm “phản quốc” hoặc “phản cuốc”, hệ thống
giữ nguyên câu, tìm tài liệu theo tên và nội dung cáo buộc, rồi rà soát các
đoạn khớp. Một lời gán nhãn không xác lập việc có cáo buộc chính thức hay bản án.
Phần giải thích dựa trên tài liệu chọn trước và nêu rõ giới hạn. Các câu có
phủ định, thuật lại lời nói hoặc nêu hành động cụ thể vẫn qua bước tách luận điểm.
Với cáo buộc, bộ lọc mạng xã hội áp dụng cho mọi lượt tìm, cả khi dịch vụ trả
lại tên miền đã yêu cầu loại trừ. Trích đoạn chỉ có giá trị bối cảnh không được
đưa vào mục trích dẫn trên báo cáo.

Hệ thống phân loại sự kiện, phát ngôn, cáo buộc và ý kiến. Ý kiến chủ quan không được chấm đúng hay sai. Với phát ngôn, đáp án chuẩn chỉ xét ai đã nói gì. Cần đối chiếu riêng sự kiện trong lời nói. Kết luận về một luận điểm không đại diện cho toàn bài hoặc quan điểm của tác giả.

Với câu phủ định tuyệt đối, hệ thống tìm phản ví dụ cùng đối tượng, thời gian và phạm vi. Một số câu đơn về tư cách quốc gia của Việt Nam và đường chín đoạn dùng tài liệu lưu sẵn trong `app/maps.py`. Muốn xác minh một ký hiệu trên ấn bản cụ thể vẫn cần xem đúng bản đồ.

Nếu AI bỏ sót nguồn, hệ thống rà lại các mục thiếu theo tối đa ba nhóm nhỏ. Khi vẫn chưa đủ kết quả hoặc bước tổng hợp lỗi, báo cáo giữ phần đã đối chiếu, đánh dấu các trích đoạn tham khảo và ghi nhận lượt chưa hoàn tất trong thống kê. Những trích đoạn này không được tính là căn cứ kết luận.

Nếu mô hình hoặc bộ từ khóa phát hiện nội dung nhạy cảm, hoặc có cáo buộc hay phát ngôn được dẫn lại, cả lượt dùng chế độ thận trọng. Mô hình dùng trích đoạn ban đầu để soạn thêm bốn truy vấn tìm tài liệu gốc, bằng chứng phủ nhận, ý kiến phản biện và phản hồi. Một số mạng xã hội và diễn đàn được loại khỏi truy vấn tìm chứng cứ và phản biện, nhưng vẫn có thể xuất hiện ở lượt tìm phản hồi.

Mở **Phạm vi tìm kiếm** để xem câu truy vấn, số kết quả, số nguồn mới hoặc lỗi dịch vụ. Truy vấn chỉ hiển thị trong báo cáo hiện tại. Mô hình phân loại trích đoạn theo nhóm tối đa 6 nguồn trước khi kết luận. Nếu có tối đa 6 nguồn bị bỏ sót hoặc trùng số thứ tự, hệ thống thử lại riêng các nguồn này một lần. Khi vẫn thiếu, báo cáo giữ các nhóm đã nhận diện và ghi rõ bước rà soát chưa hoàn tất. Vai trò của nguồn tùy thuộc vào nội dung trích đoạn, không phụ thuộc truy vấn tìm ra nguồn đó.

- **Đa dạng góc nhìn** đếm số nhóm có nguồn trong bốn nhóm xác nhận, phủ nhận, phản biện và phản hồi. Thông tin bổ sung được trình bày riêng. Ví dụ, một bài phê bình phương pháp bình chọn không chứng minh danh sách chưa từng được công bố. Có đủ bốn nhóm không bảo đảm các nguồn độc lập hay chính xác.
- **Độ đầy đủ bằng chứng** thể hiện kết quả áp dụng quy tắc kiểm chứng. Khi truy vấn bổ sung lỗi, báo cáo ghi rõ phạm vi chưa đầy đủ. Không tìm thấy nguồn trong phạm vi đã xét không có nghĩa là không tồn tại quan điểm khác.

- Yêu cầu ít nhất hai nguồn qua đối chiếu với câu trích khớp văn bản sau chuẩn hóa khoảng trắng và chữ hoa. Với cáo buộc và phát ngôn, ít nhất một nguồn phải là tài liệu gốc. Nếu còn mâu thuẫn hoặc không đủ căn cứ, kết quả chuyển sang chưa đủ bằng chứng.
- Loại khỏi phép đếm các lời đơn phương, nguồn không rõ, bản đăng lại và các nguồn cùng tên miền xuất bản với URL đầu vào. Ước tính bản trùng bằng tên miền, nguồn ban đầu do AI nhận diện và mức trùng cụm từ. Quy tắc có thể bỏ sót bản viết lại hoặc gộp nhầm các tài liệu độc lập.
- Giới hạn độ tin cậy ở mức trung bình cho nội dung nhạy cảm và kết luận dựa trên một nguồn. Đây là ngưỡng thiết kế của dự án. Độ tin cậy chưa được hiệu chuẩn thành xác suất. Hệ thống không tự kết luận về lập trường chính trị, tính hợp pháp của người nói hoặc mức độ thiên kiến của toàn bài.

## Theo dõi và đánh giá sau mỗi lượt

Sau khi gửi yêu cầu hợp lệ, xem **Observability** dưới kết quả để kiểm tra mã lượt, thời gian, số lần gọi dịch vụ và token do mô hình báo cáo. Mở **Chi tiết từng bước** để xem từng lệnh gọi theo luận điểm. Nếu dịch vụ trả HTTP 200 nhưng dữ liệu sai định dạng, bước xử lý vẫn có thể báo lỗi. Dấu gạch ngang ở mục token nghĩa là chưa có số liệu. Số token ghi nhận có thể thiếu nếu nhà cung cấp không trả dữ liệu.

Phần **Evals** thống kê lượt rà soát, nguồn qua đối chiếu, mâu thuẫn và điều chỉnh. Với mẫu đã gắn nhãn, giao diện hiển thị số lần kết luận Đúng trên các mẫu có đáp án Sai, số lần từ chối kết luận khớp nhãn và số dự đoán khớp theo mức tin cậy. Lịch sử cũ thiếu trường này không được tính vào từng nhóm độ tin cậy. Các bài kiểm thử đổi vai trong `tests/test_evidence.py` đánh giá quy tắc với dữ liệu giả lập. Muốn đo thiên kiến của mô hình cần bộ mẫu đối chứng có nhãn riêng.

Khi có đáp án từ nguồn đối chiếu độc lập, chọn **Đáp án chuẩn** cho từng luận điểm rồi nhấn **Lưu đánh giá** trước khi đổi nội dung hoặc tải lại trang. Để trống các luận điểm chưa rõ. Độ chính xác bằng số kết luận khớp đáp án chia cho số luận điểm có đáp án trong các lượt live hoàn tất. Thời gian trung bình tính cả các lượt live thất bại. Các lượt demo được loại khỏi thống kê.

Sau khi đăng nhập, ứng dụng lưu tối đa 100 lượt mỗi tài khoản trong PostgreSQL
(`factcheck.runs`). Trường `record` lưu văn bản hoặc URL đã gửi, kể cả lượt lỗi và
chạy thử. Với kết quả đã xử lý, ứng dụng lưu từng luận điểm, nhận xét, giải thích,
trích dẫn và tư liệu bối cảnh. Dữ liệu này nằm trong JSON của lượt chạy, không cần
đổi schema. Không gửi thông tin nhạy cảm hay URL có mã truy cập. Chỉ chủ tài khoản
xem được nội dung qua ứng dụng. Admin nhận thông số và nhãn khi xem lượt của người khác.

Ở chế độ không đăng nhập, ứng dụng chỉ lưu thông số kỹ thuật và nhãn đánh giá.
Không thể khôi phục nội dung các lượt cũ vốn chỉ lưu số liệu. Yêu cầu sai định dạng
bị từ chối trước khi chạy sẽ không có lịch sử.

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
