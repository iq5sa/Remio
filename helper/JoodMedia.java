import android.content.Context;
import android.content.ContextWrapper;
import android.media.MediaMetadata;
import android.media.session.MediaController;
import android.media.session.MediaSessionManager;
import android.media.session.PlaybackState;
import android.os.Looper;
import android.os.SystemClock;
import java.nio.charset.StandardCharsets;
import java.util.Base64;

/**
 * Reads and seeks whatever is playing. Runs from the adb shell, which Android lets control media:
 *   CLASSPATH=/data/local/tmp/joodmedia.jar app_process / JoodMedia info
 *   CLASSPATH=/data/local/tmp/joodmedia.jar app_process / JoodMedia seek  754000   (exact, in ms)
 *   CLASSPATH=/data/local/tmp/joodmedia.jar app_process / JoodMedia jump  -30000   (from here)
 * Prints: package, state, position, duration, can-seek (1/0) and base64 title, tab separated.
 */
public class JoodMedia {
    public static void main(String[] args) {
        int code = 1;
        try {
            Looper.prepareMainLooper();
            code = run(args);
        } catch (Throwable error) {
            Throwable cause = error.getCause() != null ? error.getCause() : error;
            System.out.println("error\t" + cause);
        }
        System.out.flush();
        System.exit(code);
    }

    private static int run(String[] args) throws Exception {
        Class<?> threads = Class.forName("android.app.ActivityThread");
        try {  // Android 12 and later: connect the media services, as every app does when it starts.
            threads.getMethod("initializeMainlineModules").invoke(null);
        } catch (NoSuchMethodException olderAndroid) {
            // Nothing to prepare there.
        }
        Object thread = threads.getMethod("systemMain").invoke(null);
        Context system = (Context) threads.getMethod("getSystemContext").invoke(thread);
        Context shell = new ContextWrapper(system) {
            @Override public String getPackageName() { return "com.android.shell"; }
            @Override public String getOpPackageName() { return "com.android.shell"; }
        };
        // This constructor is hidden from normal apps, so it has to be looked up.
        MediaSessionManager manager = MediaSessionManager.class.getConstructor(Context.class).newInstance(shell);
        MediaController player = null;
        for (MediaController each : manager.getActiveSessions(null)) {
            PlaybackState state = each.getPlaybackState();
            int now = state == null ? 0 : state.getState();
            if (now == PlaybackState.STATE_PLAYING || now == PlaybackState.STATE_BUFFERING
                    || (now == PlaybackState.STATE_PAUSED && player == null)) {
                player = each;
                if (now != PlaybackState.STATE_PAUSED) break;
            }
        }
        if (player == null) {
            System.out.println("nothing");
            return 0;
        }
        PlaybackState state = player.getPlaybackState();
        MediaMetadata about = player.getMetadata();
        long duration = about == null ? 0 : about.getLong(MediaMetadata.METADATA_KEY_DURATION);
        boolean canSeek = (state.getActions() & PlaybackState.ACTION_SEEK_TO) != 0;
        long position = state.getPosition();
        if (state.getState() == PlaybackState.STATE_PLAYING) {
            position += (long) ((SystemClock.elapsedRealtime() - state.getLastPositionUpdateTime())
                    * state.getPlaybackSpeed());
        }
        String action = args.length > 0 ? args[0] : "info";
        if (!action.equals("info")) {
            long target = Long.parseLong(args[1]) + (action.equals("jump") ? position : 0);
            target = Math.max(0, duration > 0 ? Math.min(target, Math.max(0, duration - 3000)) : target);
            if (!canSeek) {
                System.out.println("error\tThis video or app does not allow seeking.");
                return 1;
            }
            player.getTransportControls().seekTo(target);
            position = target;
        }
        String title = about == null || about.getDescription().getTitle() == null
                ? "" : about.getDescription().getTitle().toString();
        System.out.println(player.getPackageName() + "\t" + state.getState() + "\t" + position + "\t"
                + Math.max(0, duration) + "\t" + (canSeek ? 1 : 0) + "\t"
                + Base64.getEncoder().encodeToString(title.getBytes(StandardCharsets.UTF_8)));
        return 0;
    }
}
