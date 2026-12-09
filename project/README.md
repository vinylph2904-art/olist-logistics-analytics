# Olist Project — hướng dẫn chạy nhanh

Từ gốc repo, chạy `cd project` trong PowerShell, rồi thực hiện các lệnh bên dưới. Dự án dùng Python 3.11 và DuckDB cục bộ.

## Cấu trúc chính

```text
configs/                     Chính sách cảnh báo
data/raw/                    9 tệp CSV Olist gốc
data/warehouse/              DuckDB demo
data/olist_dw.duckdb          DuckDB khi dựng lại từ CSV
data/processed/              train.parquet, val.parquet và test.parquet
saved_models/                Model, metrics và kết quả dự báo
src/
  ingestion/                 Nạp dữ liệu vào Bronze
  features/                  Tạo đặc trưng và xuất Parquet
  models/                    Huấn luyện, đánh giá và xuất dự báo
  api/                       HTTP server và truy vấn DuckDB
  utils/                     Đường dẫn dùng chung
dbt_olist/                   Khai báo Bronze, model Silver/Gold và test SQL
web_dashboard/               HTML, CSS và JavaScript
notebooks/                   EDA và giải thích mô hình bằng SHAP
reports/                     Script tạo báo cáo, hình và bảng số liệu
tests/                       Kiểm thử Python
pyproject.toml               Cấu hình package và thư viện
```

## Mở bản demo

Bản demo dùng `dashboard.duckdb` và hai tệp `dashboard_joint_predictions*` trong `data/warehouse/`. Các tệp này có sẵn trong Git. Khi dựng lại từ CSV, pipeline ghi dự báo mới vào `saved_models/` và `data/olist_dw.duckdb`.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m src.api.server
```

Mở <http://127.0.0.1:8501/>. Dừng máy chủ bằng `Ctrl+C`. Sau khi sửa Python, khởi động lại máy chủ. Sau khi sửa giao diện, tải lại trình duyệt bằng `Ctrl+F5`.

## Dựng lại dữ liệu và mô hình từ CSV gốc

Sau khi cài môi trường và kiểm tra đủ 9 CSV trong `data/raw/`, chạy lần lượt:

```powershell
.venv\Scripts\python.exe -m pip install -e ".[pipeline]"
.venv\Scripts\python.exe -m src.ingestion.load_csv_to_duckdb
.venv\Scripts\dbt.exe run --project-dir dbt_olist --profiles-dir dbt_olist
.venv\Scripts\dbt.exe test --project-dir dbt_olist --profiles-dir dbt_olist
.venv\Scripts\python.exe -m src.features.export_parquet
.venv\Scripts\python.exe -m src.features.label_availability
.venv\Scripts\python.exe -m src.models.train_delivery_time
.venv\Scripts\python.exe -m src.models.train_delay_risk
.venv\Scripts\python.exe -m src.models.classification_compare
.venv\Scripts\python.exe -m src.models.historical_selection
.venv\Scripts\python.exe -m src.models.historical_test
.venv\Scripts\python.exe -m src.models.hybrid_alert_policy
.venv\Scripts\python.exe -m src.models.predict_to_gold
.venv\Scripts\python.exe -m src.models.evaluate
.venv\Scripts\python.exe -m src.api.server --database data/olist_dw.duckdb
```

`historical_test` từ chối ghi đè kết quả test đã có. Xem thêm [hướng dẫn ML](src/models/README.md), [mô hình và kiểm định kho dữ liệu](dbt_olist/README.md) và [định nghĩa dashboard](web_dashboard/README.md).

Tab Dự đoán mô phỏng hồi cứu trên đơn tháng 07–08/2018.

## Notebook EDA và SHAP

```powershell
.venv\Scripts\python.exe -m pip install -e ".[notebooks]"
.venv\Scripts\python.exe -m jupyterlab
```

Mở `notebooks/01_eda_olist.ipynb` với 9 CSV gốc. Chạy `notebooks/02_shap_analysis.ipynb` sau khi huấn luyện, đánh giá lịch sử và áp dụng chính sách cảnh báo. Mỗi notebook chứa code phân tích trong các cell để bạn có thể đọc, sửa và chạy từng bước.

## Kiểm thử và báo cáo

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe reports/scripts/chapter2_eda.py
.venv\Scripts\python.exe reports/scripts/generate_chapter3_diagrams.py
.venv\Scripts\python.exe reports/scripts/generate_chapter4_artifacts.py
```

Hai bài đối soát dashboard cần bảng fact trong kho Gold đã dựng lại. GitHub Actions dựng kho từ CSV trước khi chạy bộ test Python.

Script Chương 4 đọc kết quả ML sau khi dựng lại pipeline. Hình và bảng được ghi vào `reports/figures/` và `reports/tables/`.

## Đóng gói

Dashboard chỉ cài DuckDB theo cấu hình mặc định trong `pyproject.toml`. Dùng extra `pipeline` để cài dbt và các thư viện huấn luyện khi dựng lại dữ liệu hoặc mô hình. Tệp `requirements.txt` trỏ đến package trong repo để các nền tảng triển khai dùng Procfile có thể cài qua pip. Git giữ 9 CSV và bản demo để CI và người clone repo có dữ liệu chạy ngay. DuckDB dựng lại, Parquet và các model sinh ra được bỏ qua trong Git.
