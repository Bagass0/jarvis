import Box from '@mui/material/Box';

export default function JarvisLogo({ size = 28 }: { size?: number }) {
  return (
    <Box
      component="svg"
      viewBox="0 0 64 64"
      sx={{ width: size, height: size, flexShrink: 0 }}
      aria-hidden
    >
      <rect width="64" height="64" rx="14" fill="var(--mui-palette-primary-main)" />
      <circle cx="32" cy="32" r="14" fill="none" stroke="#fff" strokeWidth="5" />
      <circle cx="32" cy="32" r="5" fill="#fff" />
    </Box>
  );
}
