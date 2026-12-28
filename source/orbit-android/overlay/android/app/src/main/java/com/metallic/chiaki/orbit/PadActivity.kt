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
 * screen or a controller connected to the phone. The game itself is one tap away, when nobody
 * else has the picture.
 */
class PadActivity: Activity()
{
	companion object
	{
		const val EXTRA_AWAY = "away"
		private const val TAG = "Upvo"
	}

	private lateinit var store: OrbitPreferences
	private lateinit var route: OrbitRoute
	private lateinit var input: StreamInput
	private lateinit var pad: PadView
	private lateinit var status: TextView
	private lateinit var note: TextView
	private lateinit var picture: Button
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
			if(!state.resting())
				played = true
			channel?.send(state.pad())
		}
		pad = PadView(this) { input.touchControllerState = it }
		status = words(17f, R.font.outfit_semibold)
		note = words(14f, R.font.outfit_regular)
		picture = button(R.string.friend_picture, R.drawable.upvo_button) { openPicture() }
		setContentView(FrameLayout(this).apply {
			addView(ImageView(context).apply {
				setImageResource(R.drawable.upvo_landscape)
				scaleType = ImageView.ScaleType.CENTER_CROP
			}, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
			addView(pad, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
			addView(LinearLayout(context).apply {
				orientation = LinearLayout.VERTICAL
				setGravity(Gravity.CENTER_HORIZONTAL)
				setPadding(0, dp(20), 0, 0)
				addView(status, WRAP_CONTENT, WRAP_CONTENT)
				addView(note, WRAP_CONTENT, WRAP_CONTENT)
				addView(LinearLayout(context).apply {
					addView(picture, LinearLayout.LayoutParams(WRAP_CONTENT, dp(48)).apply { rightMargin = dp(10) })
					addView(button(R.string.friend_leave, R.drawable.upvo_button_outline) { leave() }, WRAP_CONTENT, dp(48))
				}, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(14) })
			}, FrameLayout.LayoutParams(dp(300), WRAP_CONTENT, Gravity.TOP or Gravity.CENTER_HORIZONTAL))
		})
		hideBars()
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
		picture.visibility = if(channel.gone) View.GONE else View.VISIBLE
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
