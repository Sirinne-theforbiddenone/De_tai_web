const STATUS_LABELS = {
  CoTheMuon: 'Có thể mượn',
  DangGiuCho: 'Đang giữ chỗ',
  DangMuon: 'Đang mượn',
  BaoTri: 'Bảo trì',
  BiHong: 'Bị hỏng',
  Mat: 'Mất',
  ChoDuyet: 'Chờ duyệt',
  DangChuanBi: 'Đang chuẩn bị',
  SanSangNhan: 'Sẵn sàng nhận',
  DaNhan: 'Đã nhận',
  DaTraHet: 'Đã trả hết',
  DaHuy: 'Đã hủy',
  NguyenVen: 'Nguyên vẹn',
  HuHong: 'Hư hỏng',
  ChuaTra: 'Chưa trả',
  DaTra: 'Đã trả',
  KhongPhat: 'Không phạt',
  ChuaThanhToan: 'Chưa thanh toán',
  DaThanhToan: 'Đã thanh toán',
}

const TONES = {
  emerald: 'bg-emerald-100 text-emerald-800',
  emeraldDot: 'bg-emerald-500',
  blue: 'bg-blue-100 text-blue-800',
  blueDot: 'bg-blue-600',
  amber: 'bg-amber-100 text-amber-800',
  amberDot: 'bg-amber-500',
  red: 'bg-red-100 text-red-700',
  redDot: 'bg-red-600',
  slate: 'bg-slate-100 text-slate-600',
  slateDot: 'bg-slate-400',
}

const STATUS_TONES = {
  CoTheMuon: 'emerald',
  DaTraHet: 'emerald',
  DaThanhToan: 'emerald',
  DaTra: 'emerald',
  SanSangNhan: 'blue',
  DangMuon: 'blue',
  DaNhan: 'blue',
  DangGiuCho: 'amber',
  DangChuanBi: 'amber',
  ChoDuyet: 'amber',
  ChuaThanhToan: 'amber',
  BaoTri: 'amber',
  DaHuy: 'red',
  BiHong: 'red',
  Mat: 'red',
  KhongPhat: 'slate',
  ChuaTra: 'slate',
}

export function AvailabilityBadge({ availableCopies }) {
  const available = availableCopies > 0
  return (
    <span className={`status-pill ${available ? TONES.emerald : TONES.red}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${available ? TONES.emeraldDot : TONES.redDot}`} />
      {available ? `Còn ${availableCopies} bản có thể mượn` : 'Hết sách'}
    </span>
  )
}

export default function StatusBadge({ status }) {
  const toneName = STATUS_TONES[status] ?? 'slate'
  return (
    <span className={`status-pill ${TONES[toneName]}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${TONES[`${toneName}Dot`]}`} />
      {STATUS_LABELS[status] ?? status}
    </span>
  )
}
