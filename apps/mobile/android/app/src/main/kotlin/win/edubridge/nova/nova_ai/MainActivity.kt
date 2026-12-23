package win.edubridge.nova.nova_ai

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Keeps the NOVA session token across app restarts. The token is encrypted
 * with an AES-GCM key that lives in the Android Keystore and never leaves it,
 * so a copied or backed-up preferences file cannot be decrypted elsewhere.
 */
private class SessionStore(context: Context) {
    private val prefs = context.getSharedPreferences("nova_session", Context.MODE_PRIVATE)

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return generator.generateKey()
    }

    fun save(token: String) {
        val cipher = Cipher.getInstance(TRANSFORM).apply { init(Cipher.ENCRYPT_MODE, key()) }
        val sealed = cipher.doFinal(token.toByteArray(Charsets.UTF_8))
        val value = Base64.encodeToString(cipher.iv, Base64.NO_WRAP) + ":" +
            Base64.encodeToString(sealed, Base64.NO_WRAP)
        prefs.edit().putString(TOKEN, value).apply()
    }

    fun load(): String? {
        val value = prefs.getString(TOKEN, null) ?: return null
        return try {
            val (iv, sealed) = value.split(":", limit = 2).map { Base64.decode(it, Base64.NO_WRAP) }
            val cipher = Cipher.getInstance(TRANSFORM)
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
            String(cipher.doFinal(sealed), Charsets.UTF_8)
        } catch (_: Exception) {
            clear() // Unreadable (e.g. restored from a backup on another phone).
            null
        }
    }

    fun clear() {
        prefs.edit().remove(TOKEN).apply()
    }

    private companion object {
        const val ALIAS = "nova_session"
        const val TOKEN = "token"
        const val TRANSFORM = "AES/GCM/NoPadding"
    }
}

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val session = SessionStore(applicationContext)
        // Language and theme: not secret, plain app-private preferences.
        val prefs = applicationContext.getSharedPreferences("nova_prefs", Context.MODE_PRIVATE)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "nova/prefs")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "load" -> result.success(
                        mapOf(
                            "language" to prefs.getString("language", null),
                            "theme" to prefs.getString("theme", null),
                        ),
                    )
                    "save" -> {
                        val language = call.argument<String>("language")
                        val theme = call.argument<String>("theme")
                        if (language !in setOf("en", "ar") || theme !in setOf("system", "light", "dark")) {
                            result.error("invalid_prefs", null, null)
                        } else {
                            prefs.edit().putString("language", language).putString("theme", theme).apply()
                            result.success(null)
                        }
                    }
                    else -> result.notImplemented()
                }
            }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "nova/session")
            .setMethodCallHandler { call, result ->
                try {
                    when (call.method) {
                        "load" -> result.success(session.load())
                        "save" -> {
                            val token = call.argument<String>("token")
                            if (token.isNullOrEmpty() || token.length > 512) {
                                result.error("invalid_token", null, null)
                            } else {
                                session.save(token)
                                result.success(null)
                            }
                        }
                        "clear" -> {
                            session.clear()
                            result.success(null)
                        }
                        else -> result.notImplemented()
                    }
                } catch (_: Exception) {
                    result.error("session_store_failed", null, null)
                }
            }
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
