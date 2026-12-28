package cu.estudioluna.liclick;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** Liclick v1.20 — Cáscara WebView para Android. Creador: Liesky Vázquez.
 *  Muestra la misma cara del teléfono (un solo HTML en assets) que se usa
 *  en el iPhone. La cara habla con el servidor de la PC por Wi-Fi local
 *  (fetch a http://<ip-de-la-pc>:8935), igual que en el iPhone: por eso
 *  la vista permite el acceso universal desde file:// y el manifiesto
 *  activa el tráfico en claro. La vista solo puede navegar dentro de la
 *  cara empaquetada (file:///android_asset/); los enlaces del menú de
 *  contacto (tel:, sms: y https://wa.me/...) se abren en las
 *  aplicaciones del teléfono (v1.17) y cualquier otra navegación se
 *  bloquea. */
public class MainActivity extends Activity {
    public static final String VERSION_APP = "1.20";
    public static final String CREADOR = "Liesky Vázquez";

    private WebView web;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        // La cara vive en file:// y habla con la PC por http://: sin esto
        // el fetch al servidor no sale.
        s.setAllowUniversalAccessFromFileURLs(true);
        s.setAllowContentAccess(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        web.setWebViewClient(new WebViewClient() {
            private boolean fueraDeLaCara(String url) {
                if (url == null) return true;
                if (url.startsWith("file:///android_asset/")) return false;
                // Menú de contacto (v1.12): llamar, mensaje y WhatsApp
                // se abren en las aplicaciones del teléfono, no dentro
                // de LICLICK. Si no hay aplicación para abrirlo, no
                // pasa nada (no se rompe la cara).
                if (url.startsWith("tel:") || url.startsWith("sms:")
                        || url.startsWith("https://wa.me/")
                        // v1.20: reporte y descarga de actualización
                        // solo del repositorio oficial.
                        || url.startsWith("https://github.com/li8898/Liclick/issues/new")
                        || url.startsWith("https://github.com/li8898/Liclick/releases/download/")) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW,
                                Uri.parse(url)));
                    } catch (ActivityNotFoundException e) {
                        // Sin aplicación para ese enlace: se queda aquí.
                    }
                    return true;
                }
                return true;
            }
            @Override
            public boolean shouldOverrideUrlLoading(WebView vista, WebResourceRequest pet) {
                return fueraDeLaCara(pet.getUrl() == null ? null : pet.getUrl().toString());
            }
            @Override
            @SuppressWarnings("deprecation")
            public boolean shouldOverrideUrlLoading(WebView vista, String url) {
                return fueraDeLaCara(url);
            }
        });
        setContentView(web);
        web.loadUrl("file:///android_asset/Liclick-v1.20.html");
    }

    /** El botón Atrás vuelve dentro de la cara si hay a dónde volver;
     *  si no, sale de la aplicación. */
    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) {
            web.goBack();
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}
