# V3.2 - Dropdown goi y Style ngay trong Pending_Material

Nhan vien chi thao tac tai ba tab: `Pending_Material`, `Pending_Color`, `Pending_Pattern`.

## Cach su dung

- Tai tab `Pending_Material`, cot **J - confirmed_style** hien danh sach lua chon rieng cho tung dong. Nhan vien can xem Product Title/Shopify de xac nhan truoc khi chon.
- Neu Title, Shopify Variant, resolved style chi ra mot Style cu the: dropdown uu tien Style chinh xac theo Material Master.
- Neu thong tin qua chung chung (vi du `Custom Shirt`): dropdown dua ra mot vai Style *co the* phu hop, khong khang dinh chac chan. Phai xem chi tiet san pham, khong chon bua.
- Neu khong co goi y du tin cay, dropdown de trong; nhan vien co the nhap Style chinh xac sau khi doi chieu Shopify.
- Cot **K - confirmed_material**: nhap chat lieu chinh xac; cot **M - status**: `APPROVE`. Cot I `scope` van la `ITEM`, `PRODUCT`, `STYLE` theo cac quy tac an toan da chot.

## Thay doi ky thuat

- Them `material_style_choices.py` lay goi y tu Material Master / aliases va cac truong title, variant_style, resolved_style. KHONG tu dong gan chat lieu.
- `material_sheet_sync.py`: sau khi dong bo `Pending_Material`, goi Sheets API `setDataValidation` theo tung dong cho cot J (startColumnIndex=9). Khong sua gia tri nhan vien da nhap.
- Danh sach lua chon cho phep nhap Style chua co trong dropdown (`strict: false`) trong truong hop can thiet. Chi co du lieu approve hop le moi duoc xu ly theo logic cu.
- Tab Color/Pattern, material mapping, rule luu tru, NBT914, GMC Write OFF: khong doi.

## Trien khai

1. Backup Google Sheets va artifact `out/`.
2. Upload noi dung `gmc_final_work/` len root GitHub repo; commit.
3. Chay `GMC Attributes Employee Google Sheets Sync (Read Only)`, `refetch_batches=1`.
4. O tab `Pending_Material`, bam cot J tren vai dong, xac nhan dropdown tuong ung voi Product Title; khong duyet hang loat khi chua QA.
5. Xac nhan test mot dong hop le, chay lai va kiem tra `Approved_Rules`, `History` do workflow tu quan ly.

Luu y: Da kiem thu offline, chua xac minh Data validation tren Google Sheets live. Goi y Style khong phai bang chung chat lieu.
