import { redirect } from "next/navigation";
import LoginForm from "@/components/LoginForm";
import { getCurrentSession } from "@/lib/auth";

export default async function LoginPage() {
  const session = await getCurrentSession();
  if (session) {
    redirect("/");
  }

  return (
    <div className="min-h-[70vh] flex items-center justify-center px-4">
      <div className="w-full max-w-md bg-white shadow sm:rounded-lg border border-gray-200 p-8 space-y-6">
        <div>
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-indigo-100 text-indigo-800">
            MerchantOp Self-Hosted
          </span>
          <h1 className="mt-3 text-2xl font-bold text-gray-900">
            Sign in to MerchantOp
          </h1>
          <p className="mt-1 text-sm text-gray-600">
            Read-only merchant operations through a secure MCP connector.
          </p>
        </div>

        <LoginForm />

        <p className="text-xs text-gray-500 border-t border-gray-200 pt-4">
          Authentication uses a server-verified password hash and a signed
          HTTP-only session cookie. WooCommerce credentials remain server-side
          only.
        </p>
      </div>
    </div>
  );
}
