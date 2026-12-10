"""Base Pydantic DTOs shared by all LMS routers, including the paginated envelope."""

from datetime import date, datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ORMModel(BaseModel):
    """Base model that can be populated from SQLAlchemy ORM objects."""

    model_config = ConfigDict(from_attributes=True)


class BookDTO(ORMModel):
    """Public representation of a book title."""

    MaDauSach: str
    TenSach: str
    TenTacGia: str
    BNB_ID: str
    NhaXuatBan: str | None = None
    NgonNgu: str
    NamXuatBan: int | None = None
    GiaBia: int


class BookCopyDTO(ORMModel):
    """Physical copy representation used by book detail and warehouse views."""

    MaBanSao: str
    MaDauSach: str
    ViTriKe: str
    TinhTrang: str


class StudentDTO(ORMModel):
    """Student account representation."""

    MaSV: str
    TenSV: str
    Email: str
    SDT: str | None = None
    is_active: bool
    NgayHetHanThe: date


class StaffDTO(ORMModel):
    """Librarian / administrator account representation."""

    MaTT: str
    TenTT: str
    Email: str
    SDT: str | None = None
    CaTruc: str | None = None
    VaiTro: str
    is_active: bool


class LoanDTO(ORMModel):
    """Loan ticket representation."""

    MaPhieu: str
    NgayYeuCau: datetime
    NgayMuon: date | None = None
    HanTra: date | None = None
    MaSV: str
    MaTT: str | None = None
    TrangThai: str
    LyDoTuChoi: str | None = None


class LoanItemDTO(ORMModel):
    """Loan line item representation including return and fine state."""

    MaPhieu: str
    MaBanSao: str
    NgayTra: date | None = None
    TinhTrangKhiTra: str | None = None
    TrangThaiTra: str
    TienPhat: int
    TrangThaiPhat: str
    LyDoPhat: str | None = None


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated envelope: items, total and page coordinates."""

    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int


class LoginRequest(BaseModel):
    """Credentials submitted by the login form."""

    email: str = Field(min_length=1)
    password: str = Field(min_length=1)


class UserInfoDTO(BaseModel):
    """Role-aware profile shared by the login response and the /me endpoint."""

    user_id: str
    role: str
    email: str
    full_name: str


class LoginResponse(BaseModel):
    """Access token plus the authenticated user's profile."""

    access_token: str
    token_type: str = "bearer"
    user: UserInfoDTO


# Ticket 10: warehouse CRUD and inventory report DTOs.


class WarehouseBookCreateRequest(BaseModel):
    """Payload for creating a book title with optional initial copies."""

    bnb_id: str = Field(min_length=1)
    ten_sach: str = Field(min_length=1)
    ten_tac_gia: str = Field(min_length=1)
    nha_xuat_ban: str | None = None
    ngon_ngu: str = "English"
    nam_xuat_ban: int | None = None
    gia_bia: int | None = None
    so_luong_ban_sao: int = Field(default=0, ge=0)
    vi_tri_ke: str = "A1-01"


class WarehouseBookUpdateRequest(BaseModel):
    """Partial metadata update for an existing book title."""

    ten_sach: str | None = None
    ten_tac_gia: str | None = None
    nha_xuat_ban: str | None = None
    ngon_ngu: str | None = None
    nam_xuat_ban: int | None = None
    gia_bia: int | None = None


class WarehouseCopyCreateRequest(BaseModel):
    """Payload for adding one physical copy under a title."""

    vi_tri_ke: str = Field(min_length=1)
    tinh_trang: str = "CoTheMuon"


class WarehouseCopyUpdateRequest(BaseModel):
    """Partial shelf/status update for one physical copy."""

    vi_tri_ke: str | None = None
    tinh_trang: str | None = None


class WarehouseBookItemDTO(ORMModel):
    """Warehouse table row: title metadata plus its physical copies."""

    MaDauSach: str
    TenSach: str
    TenTacGia: str
    BNB_ID: str
    NhaXuatBan: str | None = None
    NgonNgu: str
    NamXuatBan: int | None = None
    GiaBia: int
    total_copies: int = 0
    available_copies: int = 0
    copies: list[BookCopyDTO] = Field(default_factory=list)


class InventoryReportDTO(BaseModel):
    """Aggregated stock counts by copy status and by shelf location."""

    total_titles: int
    total_copies: int
    by_status: dict[str, int]
    by_shelf: dict[str, int]


# Ticket 03: catalog search and detail response DTOs.


class BookSearchItemDTO(BookDTO):
    """Catalog search result enriched with copy-availability counts."""

    total_copies: int
    available_copies: int


class BookDetailDTO(BookDTO):
    """Full title metadata plus the physical copies currently held for it."""

    copies: list[BookCopyDTO]
    total_copies: int
    available_copies: int


# Ticket 11: dual-format import response DTOs.


class ImportRowErrorDTO(BaseModel):
    """One rejected upload row, numbered from the file header."""

    row: int
    reason: str


class ImportResultDTO(BaseModel):
    """Outcome of a bulk catalog import, including per-row failures."""

    imported_books: int
    imported_copies: int
    skipped_duplicates: int
    errors: list[ImportRowErrorDTO]


# Ticket 04: borrow request DTOs.


class BorrowRequestDTO(BaseModel):
    """Borrow submission carrying only a title id; the owner comes from the JWT."""

    model_config = ConfigDict(extra="forbid")

    ma_dau_sach: str = Field(min_length=1)


class BorrowResponseDTO(BaseModel):
    """Confirmation of a pending loan and the copy reserved for it."""

    MaPhieu: str
    MaSV: str
    MaDauSach: str
    MaBanSao: str
    TrangThai: str


# Ticket 05: student loan tracking, self-cancel and notification inbox.


class MyLoanItemDTO(LoanItemDTO):
    """A loan line item enriched with the title it belongs to."""

    MaDauSach: str | None = None
    TenSach: str | None = None


class MyLoanDTO(LoanDTO):
    """One student loan together with all of its line items."""

    items: list[MyLoanItemDTO] = Field(default_factory=list)


class MyLoansResponseDTO(BaseModel):
    """JWT-scoped loan list split into in-progress and 3-month history views."""

    active: list[MyLoanDTO]
    history: list[MyLoanDTO]
    # Total unpaid fines across every loan, including ones outside the history
    # window, so the student can see why borrowing is blocked.
    tong_no: int = 0


class CancelLoanResponseDTO(BaseModel):
    """Result of a successful student self-cancellation."""

    MaPhieu: str
    TrangThai: str
    LyDoTuChoi: str


class NotificationDTO(ORMModel):
    """A notification row as seen by its recipient."""

    MaTB: int
    MaSV: str
    TieuDe: str
    NoiDung: str
    DaDoc: bool
    ThoiGian: datetime


class NotificationsResponseDTO(BaseModel):
    """Recipient's notifications plus their unread count."""

    items: list[NotificationDTO]
    unread_count: int


# Ticket 06: librarian approval workspace DTOs.


class LoanListItemDTO(ORMModel):
    """One loan row in the librarian approval table, with display fields."""

    MaPhieu: str
    NgayYeuCau: datetime
    NgayMuon: date | None = None
    HanTra: date | None = None
    MaSV: str
    TenSV: str
    MaTT: str | None = None
    TrangThai: str
    LyDoTuChoi: str | None = None
    MaBanSao: str | None = None
    MaDauSach: str | None = None
    TenSach: str | None = None
    ViTriKe: str | None = None


class LoanActionDTO(BaseModel):
    """Compact state returned after approve, ready or reject."""

    MaPhieu: str
    TrangThai: str
    MaTT: str | None = None
    LyDoTuChoi: str | None = None
    HanTra: date | None = None


class ApproveRequestDTO(BaseModel):
    """Approval body: the due date the librarian commits to."""

    model_config = ConfigDict(extra="forbid")

    han_tra: date


class RejectRequestDTO(BaseModel):
    """Rejection body; emptiness is validated in the service to return HTTP 400."""

    model_config = ConfigDict(extra="forbid")

    ly_do_tu_choi: str


class BulkActionRequestDTO(BaseModel):
    """Selected loan ids plus the single action to apply to all of them."""

    model_config = ConfigDict(extra="forbid")

    ma_phieu_list: list[str]
    action: Literal["approve", "ready"]


class BulkActionItemErrorDTO(BaseModel):
    """Why one loan in a bulk request could not be transitioned."""

    ma_phieu: str
    code: str
    message: str


class BulkActionResultDTO(BaseModel):
    """Successful loan ids and per-item failures from a bulk request."""

    succeeded: list[str]
    failed: list[BulkActionItemErrorDTO]


# Ticket 07: counter handover DTOs.


class HandoverRequestDTO(BaseModel):
    """Student id and copy barcode scanned at the counter."""

    model_config = ConfigDict(extra="forbid")

    ma_sv: str = Field(min_length=1)
    ma_ban_sao: str = Field(min_length=1)


class HandoverResponseDTO(BaseModel):
    """Handed-over loan with its due date and the copy now on loan."""

    MaPhieu: str
    TrangThai: str
    MaTT: str | None = None
    MaBanSao: str
    NgayMuon: date
    HanTra: date


# Ticket 08: counter returns, overdue fines and payment DTOs.


class ReturnLookupDTO(BaseModel):
    """Open loan summary with card expiry, cover price and a live fine preview."""

    MaPhieu: str
    MaSV: str
    TenSV: str
    MaBanSao: str
    MaDauSach: str
    TenSach: str
    HanTra: date | None = None
    NgayHetHanThe: date
    GiaBia: int
    OverdueDays: int
    IsCardExpired: bool
    OverdueFine: int


class ReturnRequestDTO(BaseModel):
    """Return payload: loan, scanned copy, condition and optional note."""

    model_config = ConfigDict(extra="forbid")

    ma_phieu: str = Field(min_length=1)
    ma_ban_sao: str = Field(min_length=1)
    condition: Literal["NguyenVen", "HuHong", "Mat"]
    note: str | None = None


class ReturnResponseDTO(BaseModel):
    """Processed return with its fine breakdown and resulting loan status."""

    MaPhieu: str
    MaBanSao: str
    TrangThaiTra: str
    TinhTrangKhiTra: str
    NgayTra: date | None = None
    TienPhat: int
    TrangThaiPhat: str
    LyDoPhat: str | None = None
    OverdueDays: int
    OverdueFine: int
    ConditionFee: int
    LoanTrangThai: str


class PayResponseDTO(BaseModel):
    """Fine payment confirmation; the return status is reported unchanged."""

    MaPhieu: str
    MaBanSao: str
    TrangThaiTra: str
    TrangThaiPhat: str
    TienPhat: int
    NgayThanhToan: datetime | None = None
    MaTTThu: str | None = None
    PhuongThuc: str | None = None


class FineItemDTO(BaseModel):
    """One unpaid fine with the student and title needed to collect it."""

    MaPhieu: str
    MaBanSao: str
    MaSV: str
    TenSV: str
    TenSach: str | None = None
    TienPhat: int
    LyDoPhat: str | None = None
    HanTra: date | None = None


class FineListResponseDTO(BaseModel):
    """Paginated unpaid fines plus the total debt of the whole filter."""

    items: list[FineItemDTO]
    total: int
    page: int
    page_size: int
    total_pages: int
    tong_tien: int


# Student self-service: registration, card requests and self-payment.


class RegisterRequestDTO(BaseModel):
    """Public self-registration; no card data is accepted here."""

    model_config = ConfigDict(extra="forbid")

    ma_sv: str = Field(min_length=1, max_length=30)
    ten_sv: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=6, max_length=72)


class CardStatusDTO(BaseModel):
    """The student's card state plus any request already in flight."""

    MaSV: str
    TenSV: str
    Email: str
    SDT: str | None = None
    NgayHetHanThe: date
    IsExpired: bool
    PendingRequestId: int | None = None


class CardRequestCreateDTO(BaseModel):
    """Card request body; the phone number is part of the card data."""

    model_config = ConfigDict(extra="forbid")

    sdt: str = Field(min_length=1, max_length=20)


class CardRequestDTO(BaseModel):
    """One card request as seen by the student or the admin queue."""

    MaYeuCau: int
    MaSV: str
    TenSV: str
    Email: str
    SDT: str | None = None
    TrangThai: str
    NgayYeuCau: datetime
    NgayDuyet: datetime | None = None
    MaTT: str | None = None
    NgayHetHanThe: date


class PaymentHistoryItemDTO(BaseModel):
    """A settled fine inside the payment-history window."""

    MaPhieu: str
    MaBanSao: str
    MaSV: str
    TenSV: str
    TenSach: str | None = None
    TienPhat: int
    NgayThanhToan: datetime
    PhuongThuc: str | None = None
    MaTTThu: str | None = None
    TenTT: str | None = None


# Ticket 09: overdue tracking and manual job trigger DTOs.


class OverdueLoanDTO(BaseModel):
    """Overdue loan with days late, student contact and card status."""

    MaPhieu: str
    MaSV: str
    TenSV: str
    Email: str
    SDT: str | None = None
    MaBanSao: str | None = None
    TenSach: str | None = None
    HanTra: date
    OverdueDays: int
    IsCardExpired: bool
    NgayHetHanThe: date
    IsEscalated: bool


class JobsRunResultDTO(BaseModel):
    """Outcome of a manual daily-job trigger."""

    reminders_created: int
    loans_deleted: int
    vacuumed: bool


# Ticket 12: admin account management and warehouse audit-log DTOs.


class StudentCreateRequest(BaseModel):
    """Payload for a new student account; the password is hashed by the service."""

    model_config = ConfigDict(extra="forbid")

    ma_sv: str = Field(min_length=1)
    ten_sv: str = Field(min_length=1)
    email: str = Field(min_length=1)
    password: str = Field(min_length=1)
    sdt: str | None = None
    ngay_het_han_the: date
    is_active: bool = True


class StudentUpdateRequest(BaseModel):
    """Partial update of a student's card expiry, lock state and contact info."""

    model_config = ConfigDict(extra="forbid")

    ten_sv: str | None = None
    email: str | None = None
    password: str | None = None
    sdt: str | None = None
    ngay_het_han_the: date | None = None
    is_active: bool | None = None


class StaffCreateRequest(BaseModel):
    """Payload for a new ThuThu or Admin account, with a plaintext password."""

    model_config = ConfigDict(extra="forbid")

    ma_tt: str = Field(min_length=1)
    ten_tt: str = Field(min_length=1)
    email: str = Field(min_length=1)
    password: str = Field(min_length=1)
    sdt: str | None = None
    ca_truc: str | None = None
    vai_tro: Literal["ThuThu", "Admin"] = "ThuThu"
    is_active: bool = True


class StaffUpdateRequest(BaseModel):
    """Partial update of a staff member's role, shift, lock state and password."""

    model_config = ConfigDict(extra="forbid")

    ten_tt: str | None = None
    email: str | None = None
    password: str | None = None
    sdt: str | None = None
    ca_truc: str | None = None
    vai_tro: Literal["ThuThu", "Admin"] | None = None
    is_active: bool | None = None


class AuditLogDTO(ORMModel):
    """One QuanLyKho warehouse audit row for the administrator log view."""

    MaQuanLy: int
    LoaiThaoTac: str
    ThoiGian: datetime
    MaTT: str | None = None
    MaBanSao: str | None = None
    GhiChu: str | None = None
