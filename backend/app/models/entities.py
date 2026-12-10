"""The eight LMS entities, matching the relational schema in spec §3.2."""

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, String, Text, func, text

from ..database import Base


class SinhVien(Base):
    """Student account (library card holder)."""

    __tablename__ = "SinhVien"

    MaSV = Column(String(30), primary_key=True)
    TenSV = Column(String(120), nullable=False)
    Email = Column(String(120), unique=True, nullable=False, index=True)
    SDT = Column(String(20), nullable=True)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, nullable=False, server_default=text("1"))
    NgayHetHanThe = Column(Date, nullable=False)


class ThuThu(Base):
    """Librarian or administrator account."""

    __tablename__ = "ThuThu"

    MaTT = Column(String(30), primary_key=True)
    TenTT = Column(String(120), nullable=False)
    Email = Column(String(120), unique=True, nullable=False, index=True)
    SDT = Column(String(20), nullable=True)
    CaTruc = Column(String(50), nullable=True)
    VaiTro = Column(String(20), nullable=False, server_default=text("'ThuThu'"))
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, nullable=False, server_default=text("1"))


class DauSach(Base):
    """Book title with denormalized search columns for fast SQLite filtering."""

    __tablename__ = "DauSach"

    MaDauSach = Column(String(50), primary_key=True)
    TenSach = Column(Text, nullable=False)
    TenTacGia = Column(String(255), nullable=False)
    BNB_ID = Column(String(50), unique=True, nullable=False, index=True)
    NhaXuatBan = Column(String(255), nullable=True)
    NgonNgu = Column(String(50), nullable=False, server_default=text("'English'"))
    NamXuatBan = Column(Integer, nullable=True)
    GiaBia = Column(Integer, nullable=False, server_default=text("150000"))
    TenSach_norm = Column(Text, nullable=False, index=True)
    TenTacGia_norm = Column(String(255), nullable=False, index=True)
    TenSach_abbr = Column(String(100), nullable=False, index=True)
    TenTacGia_abbr = Column(String(100), nullable=False, index=True)


class BanSaoSach(Base):
    """Physical copy of a book title."""

    __tablename__ = "BanSaoSach"

    MaBanSao = Column(String(60), primary_key=True)
    MaDauSach = Column(
        String(50),
        ForeignKey("DauSach.MaDauSach", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ViTriKe = Column(String(60), nullable=False, index=True)
    TinhTrang = Column(
        String(20),
        nullable=False,
        server_default=text("'CoTheMuon'"),
        index=True,
    )

    __table_args__ = (
        Index("ix_BanSaoSach_MaDauSach_TinhTrang", "MaDauSach", "TinhTrang"),
    )


class PhieuMuon(Base):
    """Loan request / loan ticket."""

    __tablename__ = "PhieuMuon"

    MaPhieu = Column(String(40), primary_key=True)
    NgayYeuCau = Column(DateTime, nullable=False, server_default=func.current_timestamp(), index=True)
    NgayMuon = Column(Date, nullable=True)
    HanTra = Column(Date, nullable=True, index=True)
    MaSV = Column(
        String(30),
        ForeignKey("SinhVien.MaSV"),
        nullable=False,
        index=True,
    )
    MaTT = Column(String(30), ForeignKey("ThuThu.MaTT"), nullable=True)
    TrangThai = Column(
        String(20),
        nullable=False,
        server_default=text("'ChoDuyet'"),
        index=True,
    )
    LyDoTuChoi = Column(Text, nullable=True)


class ChiTietPhieuMuon(Base):
    """Loan line item: one reserved/borrowed physical copy."""

    __tablename__ = "ChiTietPhieuMuon"

    MaPhieu = Column(
        String(40),
        ForeignKey("PhieuMuon.MaPhieu", ondelete="CASCADE"),
        primary_key=True,
    )
    MaBanSao = Column(
        String(60),
        ForeignKey("BanSaoSach.MaBanSao"),
        primary_key=True,
    )
    NgayTra = Column(Date, nullable=True)
    TinhTrangKhiTra = Column(String(20), nullable=True)
    TrangThaiTra = Column(
        String(20), nullable=False, server_default=text("'ChuaTra'")
    )
    TienPhat = Column(Integer, nullable=False, server_default=text("0"))
    TrangThaiPhat = Column(
        String(20),
        nullable=False,
        server_default=text("'KhongPhat'"),
        index=True,
    )
    LyDoPhat = Column(Text, nullable=True)
    # Payment audit: who collected the fine and when. Both stay NULL until the
    # fine is actually paid, which is what makes a payment traceable later.
    NgayThanhToan = Column(DateTime, nullable=True)
    MaTTThu = Column(String(30), ForeignKey("ThuThu.MaTT"), nullable=True)
    # TienMat (counter) or ChuyenKhoan (student self-service simulation).
    PhuongThuc = Column(String(20), nullable=True)


class QuanLyKho(Base):
    """Warehouse audit log entry."""

    __tablename__ = "QuanLyKho"

    MaQuanLy = Column(Integer, primary_key=True, autoincrement=True)
    LoaiThaoTac = Column(String(30), nullable=False)
    ThoiGian = Column(DateTime, nullable=False, server_default=func.current_timestamp())
    MaTT = Column(String(30), ForeignKey("ThuThu.MaTT"), nullable=True)
    MaBanSao = Column(
        String(60),
        ForeignKey("BanSaoSach.MaBanSao", ondelete="SET NULL"),
        nullable=True,
    )
    GhiChu = Column(Text, nullable=True)


class ThongBao(Base):
    """Notification sent to a student."""

    __tablename__ = "ThongBao"

    MaTB = Column(Integer, primary_key=True, autoincrement=True)
    MaSV = Column(
        String(30),
        ForeignKey("SinhVien.MaSV", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    TieuDe = Column(String(200), nullable=False)
    NoiDung = Column(Text, nullable=False)
    DaDoc = Column(Boolean, nullable=False, server_default=text("0"))
    ThoiGian = Column(DateTime, nullable=False, server_default=func.current_timestamp())


class YeuCauCapThe(Base):
    """Student request for a new or renewed library card."""

    __tablename__ = "YeuCauCapThe"

    MaYeuCau = Column(Integer, primary_key=True, autoincrement=True)
    MaSV = Column(
        String(30),
        ForeignKey("SinhVien.MaSV", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    TrangThai = Column(
        String(20),
        nullable=False,
        server_default=text("'ChoDuyet'"),
        index=True,
    )
    NgayYeuCau = Column(DateTime, nullable=False, server_default=func.current_timestamp())
    NgayDuyet = Column(DateTime, nullable=True)
    MaTT = Column(String(30), ForeignKey("ThuThu.MaTT"), nullable=True)
