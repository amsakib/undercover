import {
  BaggageClaim,
  Banknote,
  BookOpen,
  Bot,
  Brain,
  Calculator,
  CalendarX,
  ChartColumn,
  Check,
  ChevronDown,
  CircleHelp,
  Clock,
  FileText,
  Hand,
  History,
  IdCard,
  Inbox,
  LogOut,
  Luggage,
  Play,
  Plus,
  Reply,
  RotateCw,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Signature,
  Sparkles,
  Square,
  Stethoscope,
  TriangleAlert,
  Undo2,
  UserRound,
  UserRoundSearch,
  X,
  Zap,
  type LucideIcon,
} from "lucide-react";

/** Every icon by what it stands for. */
const ICONS = {
  claims: Inbox,
  performance: ChartColumn,
  agent: Bot,
  copilot: Sparkles,

  approve: Check,
  decline: X,
  refer: UserRoundSearch,

  start: Play,
  stop: Square,
  resume: RotateCw,
  sign_off: Signature,
  send_back: Reply,
  new: Plus,
  earlier: History,
  close: X,
  expand: ChevronDown,
  settings: Settings,
  sign_out: LogOut,

  passed: ShieldCheck,
  flagged: ShieldAlert,
  document: FileText,
  rules: BookOpen,
  memory: Brain,
  calculate: Calculator,
  paid: Banknote,
  waiting: Hand,
  problem: TriangleAlert,
  customer: UserRound,
  action: Zap,
} satisfies Record<string, LucideIcon>;

const CLAIM_TYPES: Record<string, LucideIcon> = {
  baggage: Luggage,
  baggage_delay: BaggageClaim,
  trip_delay: Clock,
  trip_cancellation: CalendarX,
  trip_interruption: Undo2,
  emergency_medical: Stethoscope,
  passport: IdCard,
};

export type IconName = keyof typeof ICONS;

export function Icon({
  name,
  size = 16,
}: Readonly<{ name: IconName; size?: number }>) {
  const Shape = ICONS[name];
  return <Shape className="icon" size={size} aria-hidden="true" />;
}

export function ClaimTypeIcon({ type }: Readonly<{ type: string }>) {
  const Shape = CLAIM_TYPES[type] ?? CircleHelp;
  return <Shape className="icon" size={20} aria-hidden="true" />;
}
