package io.github.recepyagmur.englishpractice;

import android.app.Activity;
import android.content.Intent;
import android.content.IntentSender;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.view.WindowInsets;
import android.widget.FrameLayout;

import androidx.webkit.WebViewAssetLoader;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import com.google.android.gms.auth.api.identity.AuthorizationRequest;
import com.google.android.gms.auth.api.identity.AuthorizationResult;
import com.google.android.gms.auth.api.identity.Identity;
import com.google.android.gms.common.api.Scope;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.InputStream;
import java.util.Collections;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

/**
 * English Practice on Android. The app (the computer's page, its Python code through Pyodide, the lessons and the
 * dictionary: mobile/README.md) is inside the APK and is shown in a WebView from the APK's own files: nothing is
 * downloaded and it works offline. The phone adds what a WebView lacks (window.EPAndroid):
 * Google Drive access for the sync (the phone's Google account, no browser), the phone's English voice, opening a
 * link in the browser.
 */
public class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net";
    private static final String START = "https://" + HOST + "/assets/www/index.html";
    private static final String DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file";
    private static final int REQUEST_AUTH = 7;

    private WebView web;
    private TextToSpeech tts;
    private boolean ttsReady;
    private String pendingAuth;  // the page's request waiting for the Google consent screen

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        web = new WebView(this);
        FrameLayout root = new FrameLayout(this);  // a WebView ignores its own padding: the frame keeps it
        root.setBackgroundColor(0xFF0F1115);
        root.addView(web, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(root);
        // Android 15+ draws apps under the status bar and the gesture bar: keep the page between them (and above
        // the keyboard).
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime()
                        | WindowInsets.Type.displayCutout());
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return WindowInsets.CONSUMED;
            });
        }

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);  // localStorage and IndexedDB: the learner's data
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMediaPlaybackRequiresUserGesture(false);

        WebViewAssetLoader assets = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new AppFiles())
                .build();
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return assets.shouldInterceptRequest(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (HOST.equals(url.getHost())) return false;  // the app's own pages
                openInBrowser(url.toString());                // sources, dictionaries…: the browser
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient());  // confirm() dialogs
        web.addJavascriptInterface(new Bridge(), "EPAndroid");

        // Tests only (debug build): the sync against a fake Drive on the computer (dev/tests/android_test.py).
        String driveTest = getIntent().getStringExtra("driveTest");
        if (BuildConfig.DEBUG && driveTest != null && WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
            s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);  // the fake Drive is http
            WebViewCompat.addDocumentStartJavaScript(web, "window.EP_DRIVE_TEST = {api: " + JSONObject.quote(driveTest)
                    + ", token: 'test-token'};", Collections.singleton("https://" + HOST));
        }

        tts = new TextToSpeech(this, status -> {
            ttsReady = status == TextToSpeech.SUCCESS;
            if (ttsReady) tts.setLanguage(Locale.US);
        });

        if (state == null) web.loadUrl(START);
        else web.restoreState(state);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();  // the previous page of the app (lesson → list …)
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (tts != null) tts.shutdown();
        web.destroy();
        super.onDestroy();
    }

    private void openInBrowser(String url) {
        if (!url.startsWith("https://") && !url.startsWith("http://")) return;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception ignored) {
            // no browser on the phone
        }
    }

    /* ------------------------------------------------------------------ Google Drive permission */

    /** A token for the app's own Drive files (drive.file) from the phone's Google account. Silent once allowed;
     *  otherwise Google's own consent screen when the learner tapped (interactive). */
    private void authorize(String id, boolean interactive) {
        AuthorizationRequest request = AuthorizationRequest.builder()
                .setRequestedScopes(Collections.singletonList(new Scope(DRIVE_SCOPE)))
                .build();
        Identity.getAuthorizationClient(this).authorize(request)
                .addOnSuccessListener(result -> {
                    if (!result.hasResolution()) {
                        reply(id, result.getAccessToken(), null);
                    } else if (!interactive) {
                        reply(id, null, "needs_consent");
                    } else {
                        pendingAuth = id;
                        try {
                            startIntentSenderForResult(result.getPendingIntent().getIntentSender(), REQUEST_AUTH,
                                    null, 0, 0, 0);
                        } catch (IntentSender.SendIntentException e) {
                            pendingAuth = null;
                            reply(id, null, e.getMessage());
                        }
                    }
                })
                .addOnFailureListener(e -> reply(id, null, e.getMessage()));
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQUEST_AUTH || pendingAuth == null) return;
        String id = pendingAuth;
        pendingAuth = null;
        if (resultCode != RESULT_OK) {
            reply(id, null, "cancelled");
            return;
        }
        try {
            AuthorizationResult result = Identity.getAuthorizationClient(this).getAuthorizationResultFromIntent(data);
            reply(id, result.getAccessToken(), null);
        } catch (Exception e) {
            reply(id, null, e.getMessage());
        }
    }

    private void reply(String id, String token, String error) {
        JSONObject r = new JSONObject();
        try {
            r.put("token", token == null ? JSONObject.NULL : token);
            r.put("error", error == null ? (token == null ? "no token" : JSONObject.NULL) : error);
        } catch (JSONException ignored) {
            // cannot happen with strings
        }
        String js = "window.EPAndroidReply && window.EPAndroidReply(" + JSONObject.quote(id) + ", " + r + ")";
        runOnUiThread(() -> web.evaluateJavascript(js, null));
    }

    /* ------------------------------------------------------------------- what the page can call */

    private class Bridge {
        @JavascriptInterface
        public String version() {
            return BuildConfig.VERSION_NAME;
        }

        @JavascriptInterface
        public void requestDriveToken(String id, boolean interactive) {
            runOnUiThread(() -> authorize(id, interactive));
        }

        @JavascriptInterface
        public boolean speak(String text, float rate) {
            if (!ttsReady) return false;
            tts.setSpeechRate(rate);
            tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "ep");
            return true;
        }

        @JavascriptInterface
        public void stopSpeaking() {
            if (ttsReady) tts.stop();
        }

        @JavascriptInterface
        public void openUrl(String url) {
            runOnUiThread(() -> openInBrowser(url));
        }
    }

    /* ---------------------------------------------------------- the app's files, with their types */

    private static final Map<String, String> TYPES = new HashMap<>();

    static {
        TYPES.put("html", "text/html");
        TYPES.put("js", "text/javascript");
        TYPES.put("mjs", "text/javascript");
        TYPES.put("css", "text/css");
        TYPES.put("json", "application/json");
        TYPES.put("webmanifest", "application/manifest+json");
        TYPES.put("wasm", "application/wasm");  // Pyodide: compiled while it streams in
        TYPES.put("svg", "image/svg+xml");
        TYPES.put("png", "image/png");
        TYPES.put("ico", "image/x-icon");
        TYPES.put("zip", "application/zip");
        TYPES.put("whl", "application/zip");
        TYPES.put("db", "application/octet-stream");
    }

    /** Files under assets/ (www/ = the app). The WebView's own handler guesses .mjs and .wasm wrong, and a module
     *  script or WebAssembly with the wrong type is refused. */
    private class AppFiles implements WebViewAssetLoader.PathHandler {
        @Override
        public WebResourceResponse handle(String path) {
            String name = path.replaceAll("^/+", "");
            if (name.contains("..")) return null;
            String ext = name.contains(".") ? name.substring(name.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT) : "";
            String type = TYPES.getOrDefault(ext, "application/octet-stream");
            try {
                InputStream in = getAssets().open(name);
                boolean text = type.startsWith("text/") || type.endsWith("json") || type.endsWith("+xml");
                WebResourceResponse r = new WebResourceResponse(type, text ? "utf-8" : null, in);
                Map<String, String> headers = new HashMap<>();
                headers.put("Cache-Control", "no-cache");
                r.setResponseHeaders(headers);
                return r;
            } catch (IOException e) {
                return null;
            }
        }
    }
}
