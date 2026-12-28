import React from 'react';

const Icon = ({ children, size = 22, className = '', viewBox = '0 0 24 24' }) => (
  <svg className={className} width={size} height={size} viewBox={viewBox} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {children}
  </svg>
);

export const HomeIcon = (props) => <Icon {...props}><path d="m3 10 9-7 9 7v10H5V10"/><path d="M9 20v-6h6v6"/></Icon>;
export const TrophyIcon = (props) => <Icon {...props}><path d="M8 4h8v4a4 4 0 0 1-8 0V4Z"/><path d="M8 6H4v1a5 5 0 0 0 5 5M16 6h4v1a5 5 0 0 1-5 5M12 12v5M8 20h8M9 17h6"/></Icon>;
export const ChartIcon = (props) => <Icon {...props}><path d="M5 20V10M12 20V4M19 20v-8"/></Icon>;
export const LogOutIcon = (props) => <Icon {...props}><path d="M10 17l5-5-5-5M15 12H3M14 4h5a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-5"/></Icon>;
export const SunIcon = (props) => <Icon {...props}><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></Icon>;
export const MoonIcon = (props) => <Icon {...props}><path d="M20.5 15.2A8.5 8.5 0 0 1 8.8 3.5a8.5 8.5 0 1 0 11.7 11.7Z"/></Icon>;
export const UsersIcon = (props) => <Icon {...props}><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/></Icon>;
export const StarIcon = (props) => <Icon {...props}><path d="m12 2.8 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-2.9L6.4 20l1.1-6.2L3 9.4l6.2-.9L12 2.8Z"/></Icon>;
export const ChevronIcon = ({ direction = 'right', ...props }) => <Icon {...props}><path d={direction === 'left' ? 'm15 18-6-6 6-6' : direction === 'down' ? 'm6 9 6 6 6-6' : 'm9 18 6-6-6-6'}/></Icon>;
export const CloseIcon = (props) => <Icon {...props}><path d="m6 6 12 12M18 6 6 18"/></Icon>;
export const MenuIcon = (props) => <Icon {...props}><path d="M4 6h16M4 12h16M4 18h16"/></Icon>;
export const SearchIcon = (props) => <Icon {...props}><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></Icon>;
export const PlusIcon = (props) => <Icon {...props}><path d="M12 5v14M5 12h14"/></Icon>;
export const EditIcon = (props) => <Icon {...props}><path d="m4 20 4.2-1 10.5-10.5a2.1 2.1 0 0 0-3-3L5.2 16 4 20Z"/><path d="m14.5 6.5 3 3"/></Icon>;
export const TrashIcon = (props) => <Icon {...props}><path d="M4 7h16M9 7V4h6v3M7 7l1 13h8l1-13M10 11v5M14 11v5"/></Icon>;
export const CalendarIcon = (props) => <Icon {...props}><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/></Icon>;
export const CheckIcon = (props) => <Icon {...props}><path d="m5 12 4 4L19 6"/></Icon>;
export const MoreIcon = (props) => <Icon {...props}><circle cx="5" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1" fill="currentColor" stroke="none"/></Icon>;
export const RefreshIcon = (props) => <Icon {...props}><path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.1 9a7 7 0 0 1 11.5-2L20 9M4 15l2.4 2a7 7 0 0 0 11.5-2"/></Icon>;
export const SettingsIcon = (props) => <Icon {...props}><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1a1.7 1.7 0 0 0 1.9.3A1.7 1.7 0 0 0 10 3V2.8h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z"/></Icon>;
export const LeaderboardIcon = (props) => <Icon {...props}><path d="M4 20v-7h5v7M10 20V4h5v16M16 20v-11h4v11M2 20h20"/></Icon>;
export const AssistantIcon = (props) => <Icon {...props}><rect x="4" y="6" width="16" height="13" rx="3"/><path d="M9 11h.01M15 11h.01M9 15h6M12 3v3"/></Icon>;
export const ShieldIcon = (props) => <Icon {...props}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></Icon>;
export const TagIcon = (props) => <Icon {...props}><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></Icon>;
export const WorkflowIcon = (props) => <Icon {...props}><rect x="3" y="3" width="6" height="6" rx="1"/><rect x="15" y="15" width="6" height="6" rx="1"/><rect x="15" y="3" width="6" height="6" rx="1"/><path d="M9 6h6M18 9v6M9 6v12h6"/></Icon>;
export const CopyIcon = (props) => <Icon {...props}><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></Icon>;
export const AlertTriangleIcon = (props) => <Icon {...props}><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></Icon>;
export const FilterIcon = (props) => <Icon {...props}><polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/></Icon>;
export const BuildingIcon = (props) => <Icon {...props}><path d="M3 21h18M5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16M9 7h2M13 7h2M9 11h2M13 11h2M9 15h2M13 15h2"/></Icon>;
export const BriefcaseIcon = (props) => <Icon {...props}><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18"/></Icon>;
export const DocumentIcon = (props) => <Icon {...props}><path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7Z"/><path d="M14 2v5h5M9 13h6M9 17h4"/></Icon>;
export const ChecklistIcon = (props) => <Icon {...props}><rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7.5 10 1.5 1.5 3-3M14 10h3M7.5 15l1.5 1.5 3-3M14 15h3"/></Icon>;
export const BookIcon = (props) => <Icon {...props}><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"/></Icon>;
export const ClockIcon = (props) => <Icon {...props}><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></Icon>;
export const ArrowLeftIcon = (props) => <Icon {...props}><path d="M19 12H5M12 19l-7-7 7-7"/></Icon>;
export const UserIcon = (props) => <Icon {...props}><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></Icon>;
export const UploadIcon = (props) => <Icon {...props}><path d="M12 15V3m0 0 4 4m-4-4L8 7M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></Icon>;
export const DownloadIcon = (props) => <Icon {...props}><path d="M12 3v12m0 0 4-4m-4 4-4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></Icon>;
export const PaperclipIcon = (props) => <Icon {...props}><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"/></Icon>;

export const CompareIcon = (props) => (
  <Icon {...props}>
    <rect x="3" y="4" width="7" height="16" rx="1.5" />
    <rect x="14" y="4" width="7" height="16" rx="1.5" />
    <path d="M6.5 9h.01M6.5 13h.01M17.5 9h.01M17.5 13h.01" />
  </Icon>
);

export const RouteIcon = (props) => (
  <Icon {...props}>
    <circle cx="6" cy="18" r="2.5" />
    <circle cx="18" cy="6" r="2.5" />
    <path d="M8.5 18H13a3 3 0 0 0 0-6h-2a3 3 0 0 1 0-6h4.5" />
  </Icon>
);

export const PlayIcon = (props) => (
  <Icon {...props}>
    <polygon points="6 4 20 12 6 20 6 4" />
  </Icon>
);

export const GanttIcon = (props) => (
  <Icon {...props}>
    <path d="M4 6h8M8 12h10M11 18h9M4 4v16" />
  </Icon>
);

export const ListIcon = (props) => (
  <Icon {...props}>
    <path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01" />
  </Icon>
);

export const MicIcon = (props) => (
  <Icon {...props}>
    <rect x="9" y="2.5" width="6" height="11" rx="3" />
    <path d="M5 10.5a7 7 0 0 0 14 0M12 17.5V21.5M8.5 21.5h7" />
  </Icon>
);

export const PinIcon = (props) => (
  <Icon {...props}>
    <path d="M12 17v5M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16h14v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6a1 1 0 0 1 1-1 1 1 0 0 0 1-1V3H7v1a1 1 0 0 0 1 1 1 1 0 0 1 1 1v4.76Z" />
  </Icon>
);

export const BrandMark = ({ className = '' }) => (
  <svg className={className} width="58" height="58" viewBox="0 0 64 64" aria-label="Геймификация" role="img">
    <g fill="none" stroke="currentColor" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M20 12h24v12a12 12 0 0 1-24 0V12Z" fill="currentColor"/>
      <path d="M20 16h-8v5a11 11 0 0 0 10 11M44 16h8v5a11 11 0 0 1-10 11"/>
      <path d="M32 36v10M23 52h18"/>
    </g>
    <text x="32" y="31" textAnchor="middle" fill="white" fontFamily="Arial, sans-serif" fontSize="21" fontWeight="800">G</text>
  </svg>
);
