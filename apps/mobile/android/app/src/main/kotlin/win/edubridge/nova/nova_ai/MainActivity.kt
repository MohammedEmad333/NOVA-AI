package win.edubridge.nova.nova_ai

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "nova/browser")
            .setMethodCallHandler { call, result ->
                if (call.method != "openProviderSettings") {
                    result.notImplemented()
                    return@setMethodCallHandler
                }
                val origin = Uri.parse(call.argument<String>("origin") ?: "")
                if (origin.scheme != "https" || origin.host.isNullOrEmpty() ||
                    origin.userInfo != null || !origin.path.isNullOrEmpty() ||
                    origin.query != null || origin.fragment != null
                ) {
                    result.error("invalid_origin", null, null)
                    return@setMethodCallHandler
                }
                val settings = origin.buildUpon().path("/").appendQueryParameter("providers", "1").build()
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, settings).addCategory(Intent.CATEGORY_BROWSABLE))
                    result.success(null)
                } catch (_: ActivityNotFoundException) {
                    result.error("browser_unavailable", null, null)
                }
            }
    }
}
