package io.github.cgutthub.distillwire;

import android.app.Activity;
import android.os.Bundle;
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
        setContentView(webView);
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
