import "./style.css";
import { cookies } from "next/headers";
export const metadata = {
  title: "NOVA AI",
  description: "Manage your AI provider credentials",
};
export default async function Layout({
  children,
}: {
  children: React.ReactNode;
}) {
  const ar = (await cookies()).get("nova-language")?.value === "ar";
  return (
    <html lang={ar ? "ar" : "en"} dir={ar ? "rtl" : "ltr"}>
      <body>{children}</body>
    </html>
  );
}
