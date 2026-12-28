// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import android.app.Activity
import android.content.Intent
import android.content.pm.ActivityInfo
import android.graphics.Color
import android.os.Bundle
import android.util.Log
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.res.ResourcesCompat
import com.metallic.chiaki.R
import com.metallic.chiaki.common.MacAddress
import com.metallic.chiaki.common.Preferences
import com.metallic.chiaki.common.RegisteredHost
import com.metallic.chiaki.common.getDatabase
import com.metallic.chiaki.lib.ConnectInfo
import com.metallic.chiaki.lib.ControllerState
import com.metallic.chiaki.session.StreamInput
import com.metallic.chiaki.stream.StreamActivity

/**
 * Inside a friend's PS5: this phone is a controller of its own there, with the buttons on the
 * screen or a controller connected to the phone. The friend chooses, on coming in and at any time
 * after, to see the PS5's screen behind the controls or to use the controls alone.
 */
class PadActivity: Activity()
{
	companion object
	{
		const val EXTRA_AWAY = "away"
		private const val TAG = "Upvo"
		private const val STATE_WATCH = "watch"
	}

	private lateinit var store: OrbitPreferences
	private lateinit var route: OrbitRoute
	private lateinit var input: StreamInput
	private lateinit var pad: PadView
	private lateinit var status: TextView
	private lateinit var note: TextView
	private lateinit var picture: Button
	private lateinit var menu: LinearLayout
	private lateinit var question: LinearLayout
	private lateinit var surface: SurfaceView
	private var surfaceReady = false
	/** null until the friend chooses */
	private var watch: Boolean? = null
	private var player: ScreenPlayer? = null
	private var live = false
	private var channel: RoomChannel? = null
	private var opening: OrbitFlow? = null
	private var leaving = false
	private var played = false

	private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()

	override fun onCreate(savedInstanceState: Bundle?)
	{
		super.onCreate(savedInstanceState)
		store = OrbitPreferences(this, friend = true)
		val away = intent.getBooleanExtra(EXTRA_AWAY, false)
		val token = store.homeKey
		val address = if(away) OrbitFlow.LOOPBACK else store.host
		if(token == null || address == null)
		{
			finish()
			return
		}
		route = OrbitRoute(address, token, away)
		requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
		window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
		window.statusBarColor = Color.TRANSPARENT
		window.navigationBarColor = Color.TRANSPARENT
		input = StreamInput(applicationContext, Preferences(this))
		input.controllerStateChangedCallback = { state ->
			if(!played && !state.resting())
			{
				played = true
				show()
			}
			channel?.send(state.pad())
		}
		pad = PadView(this) { input.touchControllerState = it }
		status = words(17f, R.font.outfit_semibold)
		note = words(14f, R.font.outfit_regular)
		picture = button(R.string.friend_picture, R.drawable.upvo_button) { choose(watch != true) }
		watch = savedInstanceState?.getInt(STATE_WATCH, -1)?.takeIf { it >= 0 }?.let { it == 1 }
		surface = SurfaceView(this).apply {
			visibility = View.GONE
			holder.addCallback(object: SurfaceHolder.Callback {
				override fun surfaceCreated(holder: SurfaceHolder) { surfaceReady = true; startScreen() }
				override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) { }
				override fun surfaceDestroyed(holder: SurfaceHolder) { surfaceReady = false; stopScreen() }
			})
		}
		setContentView(FrameLayout(this).apply {
			addView(ImageView(context).apply {
				setImageResource(R.drawable.upvo_landscape)
				scaleType = ImageView.ScaleType.CENTER_CROP
			}, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
			addView(surface, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT, Gravity.CENTER))
			addView(pad, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
			menu = LinearLayout(context).apply {
				orientation = LinearLayout.VERTICAL
				setGravity(Gravity.CENTER_HORIZONTAL)
				setPadding(0, dp(20), 0, 0)
				addView(status, WRAP_CONTENT, WRAP_CONTENT)
				addView(note, WRAP_CONTENT, WRAP_CONTENT)
				addView(LinearLayout(context).apply {
					addView(picture, LinearLayout.LayoutParams(WRAP_CONTENT, dp(48)).apply { rightMargin = dp(10) })
					addView(button(R.string.friend_leave, R.drawable.upvo_button_outline) { leave() }, WRAP_CONTENT, dp(48))
				}, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(14) })
			}
			addView(menu, FrameLayout.LayoutParams(dp(300), WRAP_CONTENT, Gravity.TOP or Gravity.CENTER_HORIZONTAL))
			question = LinearLayout(context).apply {
				orientation = LinearLayout.VERTICAL
				setGravity(Gravity.CENTER)
				setBackgroundColor(Color.argb(225, 11, 6, 22))
				// Nothing behind the question gets a touch
				isClickable = true
				addView(words(24f, R.font.outfit_semibold).apply { setText(R.string.friend_question) }, WRAP_CONTENT, WRAP_CONTENT)
				addView(words(15f, R.font.outfit_regular).apply { setText(R.string.friend_question_detail) }, WRAP_CONTENT, WRAP_CONTENT)
				addView(LinearLayout(context).apply {
					addView(button(R.string.friend_see, R.drawable.upvo_button) { choose(true) }, LinearLayout.LayoutParams(dp(210), dp(64)).apply { rightMargin = dp(16) })
					addView(button(R.string.friend_only, R.drawable.upvo_button) { choose(false) }, dp(210), dp(64))
				}, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(24) })
			}
			addView(question, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
		})
		hideBars()
	}

	override fun onSaveInstanceState(outState: Bundle)
	{
		super.onSaveInstanceState(outState)
		outState.putInt(STATE_WATCH, watch?.let { if(it) 1 else 0 } ?: -1)
	}

	/** To see the screen, or to use the controller alone */
	private fun choose(see: Boolean)
	{
		watch = see
		note.text = ""
		if(see)
		{
			surface.visibility = View.VISIBLE
			startScreen()
		}
		else
		{
			stopScreen()
			surface.visibility = View.GONE
		}
		show()
	}

	private fun startScreen()
	{
		if(watch != true || !surfaceReady || player != null || !::route.isInitialized || leaving)
			return
		note.setText(R.string.friend_picture_opening)
		val made = ScreenPlayer(RoomScreen(route.address, route.token), surface.holder.surface) {
			runOnUiThread {
				live = true
				note.text = ""
				fit()
				show()
			}
		}
		player = made
		Thread({
			val why = made.play()
			runOnUiThread { if(player === made) { player = null; live = false; if(!isDestroyed) ended(why) } }
		}, "Upvo screen").start()
	}

	private fun stopScreen()
	{
		player?.stop()
		player = null
		live = false
	}

	/** The PS5's picture is 16:9, whole on every phone */
	private fun fit()
	{
		val parent = surface.parent as View
		val width = minOf(parent.width, parent.height * 16 / 9)
		surface.layoutParams = FrameLayout.LayoutParams(width, width * 9 / 16, Gravity.CENTER)
	}

	private fun ended(why: String?)
	{
		if(why == null || watch != true)
			return
		watch = false
		surface.visibility = View.GONE
		show()
		if(why == "connection" || why == "pairing" || why == "decoder")
			// This PS5 can't pass its screen on: straight from it, which one person at a time can do
			openPicture()
		else
			note.setText(when(why)
			{
				"busy" -> R.string.friend_screen_busy
				"setup" -> R.string.friend_picture_setup
				"passcode" -> R.string.friend_screen_passcode
				"off" -> R.string.friend_screen_off
				else -> R.string.friend_screen_ended
			})
	}

	private fun words(size: Float, face: Int) = TextView(this).apply {
		textSize = size
		typeface = ResourcesCompat.getFont(context, face)
		setTextColor(Color.WHITE)
		gravity = Gravity.CENTER
	}

	private fun button(label: Int, background: Int, action: () -> Unit) = Button(this).apply {
		setText(label)
		setAllCaps(false)
		textSize = 16f
		typeface = ResourcesCompat.getFont(context, R.font.outfit_semibold)
		setTextColor(Color.WHITE)
		backgroundTintList = null
		stateListAnimator = null
		setBackgroundResource(background)
		setPadding(dp(18), 0, dp(18), 0)
		// A controller's buttons play; they never press the ones on this screen
		isFocusable = false
		setOnClickListener { action() }
	}

	@Suppress("DEPRECATION")
	private fun hideBars()
	{
		window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_LAYOUT_STABLE or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or
			View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or
			View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
	}

	override fun onWindowFocusChanged(hasFocus: Boolean)
	{
		super.onWindowFocusChanged(hasFocus)
		if(hasFocus)
			hideBars()
		else if(::pad.isInitialized)
		{
			pad.release()
			input.releaseAll()
		}
	}

	// The picture has the controller itself, so this one is there only while this screen is

	override fun onStart()
	{
		super.onStart()
		if(!::route.isInitialized || leaving)
			return
		if(route.away) OrbitNetwork.useAny(this) else OrbitNetwork.useLocal(this)
		channel = RoomChannel(route.address, route.token) { runOnUiThread { if(!isDestroyed) show() } }.start()
		show()
	}

	override fun onStop()
	{
		super.onStop()
		channel?.stop()
		channel = null
		stopScreen()
	}

	override fun onDestroy()
	{
		opening?.cancel()
		super.onDestroy()
	}

	private fun show()
	{
		val channel = channel ?: return
		status.setText(when
		{
			channel.gone -> R.string.friend_pad_gone
			!channel.connected || channel.pad == RoomChannel.Pad.MAKING -> R.string.friend_pad_making
			channel.pad == RoomChannel.Pad.FAILED -> R.string.friend_pad_failed
			channel.allowed and 1 == 0 -> R.string.friend_pad_paused
			played -> R.string.friend_pad_playing
			else -> R.string.friend_pad_live
		})
		if(channel.gone)
			stopScreen()
		picture.visibility = if(channel.gone) View.GONE else View.VISIBLE
		picture.setText(if(watch == true) R.string.friend_only else R.string.friend_picture)
		question.visibility = if(watch == null && !channel.gone) View.VISIBLE else View.GONE
		// Over the game, only what matters stays: the words go once the controller plays
		pad.alpha = if(live) .55f else 1f
		status.visibility = if(live && channel.pad == RoomChannel.Pad.LIVE && played && channel.allowed and 1 != 0) View.GONE else View.VISIBLE
	}

	private fun ControllerState.pad() = PadState.of(buttons.toInt(), l2State.toInt(), r2State.toInt(), leftX.toInt(), leftY.toInt(), rightX.toInt(), rightY.toInt())
	private fun ControllerState.resting() = pad().resting

	override fun dispatchKeyEvent(event: KeyEvent) =
		(::input.isInitialized && event.keyCode != KeyEvent.KEYCODE_BACK && input.dispatchKeyEvent(event)) || super.dispatchKeyEvent(event)

	override fun onGenericMotionEvent(event: MotionEvent) =
		(::input.isInitialized && input.onGenericMotionEvent(event)) || super.onGenericMotionEvent(event)

	@Deprecated("Deprecated in Java")
	override fun onBackPressed() = leave()

	private fun leave()
	{
		if(leaving)
			return
		leaving = true
		opening?.cancel()
		channel?.stop()
		Thread({
			OrbitFlow(store, store::engine).leaveFriend(route)
			runOnUiThread { finish() }
		}, "Upvo leave").start()
	}

	/** Pairs with this PS5 the first time, then opens the stream */
	private fun openPicture()
	{
		if(opening != null)
			return
		val flow = OrbitFlow(store, store::engine)
		opening = flow
		picture.isEnabled = false
		note.setText(R.string.friend_picture_opening)
		Thread({
			var error: String? = null
			var info: ConnectInfo? = null
			try
			{
				info = connection(flow)
			}
			catch(e: OrbitException)
			{
				Log.w(TAG, "No picture: ${e.code}")
				error = when(e.code)
				{
					"busy", "streaming" -> getString(R.string.friend_picture_busy)
					"activation_required", "remote_play_disabled", "recovery_required" -> getString(R.string.friend_picture_setup)
					else -> errorText(this, e.code)
				}
			}
			catch(e: RuntimeException)
			{
				Log.e(TAG, "No picture", e)
				error = getString(R.string.orbit_error_other, e.javaClass.simpleName)
			}
			runOnUiThread {
				opening = null
				if(isDestroyed || leaving)
					return@runOnUiThread
				picture.isEnabled = true
				note.text = error ?: ""
				if(info != null)
					startActivity(Intent(this, StreamActivity::class.java)
						.putExtra(StreamActivity.EXTRA_CONNECT_INFO, info)
						.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
			}
		}, "Upvo picture").start()
	}

	private fun connection(flow: OrbitFlow): ConnectInfo
	{
		val database = getDatabase(this)
		fun saved() = store.mac.takeIf { it >= 0 }?.let { database.registeredHostDao().getByMac(MacAddress(it)).blockingGet() }
		val user = OrbitHelper(route.address, route.token).status()
		if(store.identity != user.identity || saved() == null)
		{
			val registered = flow.pair(route) { address, pin, account -> registerConsole(address, pin, account) }
			database.saveRegisteredHost(RegisteredHost(registered), null)
			store.mac = MacAddress(registered.serverMac).value
		}
		else
			// Says so now if somebody else has the picture, rather than from inside the player
			flow.available(route)
		val host = saved() ?: throw OrbitException("not_paired")
		val preferences = Preferences(this)
		return ConnectInfo(true, route.address, host.rpRegistKey, host.rpKey,
			preferences.videoProfile(MacAddress(store.mac), true, away = route.away),
			enableDualSense = false, orbit = true, friend = true)
	}
}
