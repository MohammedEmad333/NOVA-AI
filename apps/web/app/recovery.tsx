"use client";
import {useState} from "react";
import {api} from "../../../packages/api-client";
export default function Recovery({ar}:{ar:boolean}){
 const [purpose,setPurpose]=useState("verify"),[status,setStatus]=useState("");const t=(en:string,a:string)=>ar?a:en;
 async function action(fn:()=>Promise<unknown>,success:string){try{await fn();setStatus(success)}catch(e){setStatus(e instanceof Error?e.message:"request_failed")}}
 return <details className="recovery"><summary>{t("Verify email or recover password","تأكيد البريد أو استعادة كلمة المرور")}</summary>
 <select aria-label={t("Purpose","العملية")} value={purpose} onChange={e=>setPurpose(e.target.value)}><option value="verify">{t("Verify email","تأكيد البريد")}</option><option value="recover">{t("Reset password","تغيير كلمة المرور")}</option></select>
 <form className="stack" onSubmit={e=>{e.preventDefault();const email=new FormData(e.currentTarget).get("email");void action(()=>api("accounts/request-code","POST",{email,purpose}),t("Check your email for the code.","تحقق من بريدك للحصول على الرمز."))}}><label>{t("Account email","بريد الحساب")}<input type="email" name="email" required/></label><button>{t("Request code","طلب رمز")}</button></form>
 <form className="stack" onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);void action(()=>api("accounts/redeem","POST",{token:f.get("code"),password:f.get("password")}),t("Complete. You can sign in.","تم. يمكنك تسجيل الدخول."))}}><label>{t("Email code","رمز البريد")}<input type="password" name="code" required/></label><label>{t("New password","كلمة مرور جديدة")}<input name="password" type="password" minLength={12} required/></label><button>{t("Confirm","تأكيد")}</button></form><p role="status" className="recovery-status">{status}</p></details>
}
