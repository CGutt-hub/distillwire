package io.github.cgutthub.distillwire;

import android.app.Activity;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private WebView webView;
    private PyObject mobile;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(this));
        }
        mobile = Python.getInstance().getModule("mobile");

        webView = new WebView(this);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        webView.setWebViewClient(new WebViewClient());
        webView.addJavascriptInterface(new Bridge(), "Android");
        // Android 15 (targetSdk 35) erzwingt Edge-to-Edge: Inhalt würde sonst
        // unter Status-/Navigationsleiste rutschen und den Titel verdecken.
        // System-Bar-Insets als Padding auf die WebView anwenden.
        webView.setBackgroundColor(Color.rgb(0x0f, 0x0f, 0x0f));
        webView.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                android.graphics.Insets bars =
                        insets.getInsets(WindowInsets.Type.systemBars());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            } else {
                view.setPadding(insets.getSystemWindowInsetLeft(),
                        insets.getSystemWindowInsetTop(),
                        insets.getSystemWindowInsetRight(),
                        insets.getSystemWindowInsetBottom());
            }
            return insets;
        });
        setContentView(webView);
        webView.requestApplyInsets();
        webView.loadUrl("file:///android_asset/index.html");
    }

    private void pushState(String json) {
        webView.post(() -> webView.evaluateJavascript("window.onState(" + json + ")", null));
    }

    private class Bridge {
        @JavascriptInterface
        public void ready() {
            executor.execute(() ->
                    pushState(mobile.callAttr("init", getFilesDir().getAbsolutePath()).toString()));
        }

        @JavascriptInterface
        public void poll() {
            executor.execute(() -> pushState(mobile.callAttr("poll").toString()));
        }

        @JavascriptInterface
        public void addClaim(String text, String channel) {
            executor.execute(() -> pushState(mobile.callAttr("add_claim", text, channel).toString()));
        }
    }

    @Override
    protected void onDestroy() {
        executor.shutdownNow();
        super.onDestroy();
    }
}
