import type { Metadata } from "next";
import { IBM_Plex_Mono, Inter, Space_Grotesk } from "next/font/google";
import "./globals.css";

const spaceGrotesk = Space_Grotesk({
  subsets: ["latin"],
  variable: "--font-display",
  weight: ["400", "500", "600", "700"],
  display: "swap",
});

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

const ibmPlexMono = IBM_Plex_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
  weight: ["400", "500", "600"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "SatQuery AI — Earth Observation & Geospatial Intelligence",
  description:
    "Explore Earth through live Sentinel-2 multispectral imagery, Sentinel-1 SAR radar observations, 13-band U-Net land-cover segmentation, and evidence-grounded geospatial intelligence.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${spaceGrotesk.variable} ${inter.variable} ${ibmPlexMono.variable} scroll-smooth`}
    >
      <body className="font-sans bg-[#04070D] text-[#EAF2F8] antialiased overflow-x-hidden selection:bg-[#8BD8F7]/25 selection:text-[#EAF2F8]">
        {children}
      </body>
    </html>
  );
}
