const STEPS = [
  { key: 'ChoDuyet', label: 'Chờ duyệt' },
  { key: 'DangChuanBi', label: 'Đang chuẩn bị' },
  { key: 'SanSangNhan', label: 'Sẵn sàng nhận' },
  { key: 'DaNhan', label: 'Đã nhận' },
]

export default function LoanStepper({ trangThai }) {
  const currentIndex = STEPS.findIndex((step) => step.key === trangThai)
  const completed = trangThai === 'DaTraHet' ? STEPS.length : currentIndex

  return (
    <ol className="flex flex-wrap items-center gap-x-2 gap-y-2" aria-label="Tiến trình mượn sách">
      {STEPS.map((step, index) => {
        const done = index < completed
        const active = index === currentIndex
        return (
          <li key={step.key} className="flex items-center gap-2">
            <span
              className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold ${
                done
                  ? 'bg-emerald-600 text-white'
                  : active
                    ? 'bg-primary text-white'
                    : 'bg-slate-200 text-slate-500'
              }`}
            >
              {done ? '✓' : index + 1}
            </span>
            <span
              className={`text-xs ${
                done || active ? 'font-medium text-slate-800' : 'text-slate-400'
              }`}
            >
              {step.label}
            </span>
            {index < STEPS.length - 1 && <span className="mx-1 h-px w-4 bg-slate-300" />}
          </li>
        )
      })}
    </ol>
  )
}
