// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import android.app.Activity
import android.content.Intent
import android.graphics.Typeface
import android.os.Bundle
import android.text.InputType
import android.util.Base64
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import com.metallic.chiaki.R
import com.metallic.chiaki.common.MacAddress
import com.metallic.chiaki.common.Preferences
import com.metallic.chiaki.common.RegisteredHost
import com.metallic.chiaki.common.ext.fitSystemBars
import com.metallic.chiaki.common.getDatabase
import com.metallic.chiaki.lib.ChiakiLog
import com.metallic.chiaki.lib.ConnectInfo
import com.metallic.chiaki.lib.CreateError
import com.metallic.chiaki.lib.Regist
import com.metallic.chiaki.lib.RegistEvent
import com.metallic.chiaki.lib.RegistEventSuccess
import com.metallic.chiaki.lib.RegistHost
import com.metallic.chiaki.lib.RegistInfo
import com.metallic.chiaki.lib.Target
import com.metallic.chiaki.settings.SettingsActivity
import com.metallic.chiaki.stream.StreamActivity
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit

/** Pairs with the Orbit Play helper on the PS5 and plays, at home or away */
class OrbitActivity: Activity()
{
	companion object
	{
		private const val TAG = "Orbit"
		private const val REGISTER_TIMEOUT_S = 35L
		private const val STATE_PAIRING = "pairing"
	}

	private lateinit var store: OrbitPreferences
	private lateinit var content: LinearLayout
	private lateinit var message: TextView
	private lateinit var progress: ProgressBar
	private lateinit var cancel: Button
	private val actions = mutableListOf<View>()

	/** The action running now (main thread only) */
	private var running: OrbitFlow? = null
	private var pairing = false

	override fun onCreate(savedInstanceState: Bundle?)
	{
		super.onCreate(savedInstanceState)
		store = OrbitPreferences(this)
		pairing = savedInstanceState?.getBoolean(STATE_PAIRING) ?: false
		val padding = dp(24)
		content = LinearLayout(this).apply {
			orientation = LinearLayout.VERTICAL
			setPadding(padding, padding, padding, padding)
		}
		val scroll = ScrollView(this).apply {
			isFillViewport = true
			addView(content, MATCH_PARENT, WRAP_CONTENT)
		}
		setContentView(scroll)
		scroll.fitSystemBars(keyboard = true)
		show()
	}

	override fun onSaveInstanceState(outState: Bundle)
	{
		super.onSaveInstanceState(outState)
		outState.putBoolean(STATE_PAIRING, pairing)
	}

	override fun onDestroy()
	{
		running?.cancel()
		super.onDestroy()
	}

	private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()

	private fun add(view: View, top: Int = 12)
	{
		content.addView(view, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(top) })
	}

	private fun text(value: String, size: Float = 16f) = TextView(this).apply {
		text = value
		textSize = size
	}

	private fun button(label: Int, action: () -> Unit) = Button(this).apply {
		setText(label)
		setAllCaps(false)
		textSize = 17f
		minimumHeight = dp(56)
		setOnClickListener { action() }
		actions += this
	}

	private fun field(label: Int, type: Int, value: String?) = EditText(this).apply {
		setHint(label)
		inputType = type
		setText(value)
		textSize = 18f
		actions += this
	}

	/** Builds the screen for what is set up */
	private fun show(notice: String? = null)
	{
		content.removeAllViews()
		actions.clear()
		val header = LinearLayout(this).apply {
			setGravity(Gravity.CENTER_VERTICAL)
			addView(ImageView(context).apply { setImageResource(R.mipmap.ic_launcher) }, dp(56), dp(56))
			addView(text(getString(R.string.orbit_title), 28f).apply {
				typeface = Typeface.DEFAULT_BOLD
				setPadding(dp(14), 0, 0, 0)
			})
		}
		add(header, 0)
		val paired = store.identity != null && store.mac >= 0
		if(paired && !pairing)
		{
			val away = store.linkKey != null
			add(text(getString(R.string.orbit_paired, store.host) + "\n" +
				getString(if(away) R.string.orbit_away_on else R.string.orbit_away_off)))
			add(button(R.string.orbit_play) { play() }.apply { requestFocus() }, 24)
			add(button(if(away) R.string.orbit_away_disable else R.string.orbit_away_enable) { setAway(!away) })
			add(button(R.string.orbit_settings) { startActivity(Intent(this, SettingsActivity::class.java)) })
			add(button(R.string.orbit_again) { pairing = true; show() })
		}
		else
		{
			add(text(getString(R.string.orbit_intro)))
			val host = field(R.string.orbit_host, InputType.TYPE_CLASS_PHONE, store.host)
			val code = field(R.string.orbit_code, InputType.TYPE_CLASS_NUMBER, null)
			add(host, 24)
			add(code)
			add(button(R.string.orbit_pair) { pair(host.text.toString().trim(), code.text.toString().trim()) }, 24)
			if(paired)
				add(button(R.string.orbit_cancel) { pairing = false; show() })
		}
		progress = ProgressBar(this).apply { visibility = View.GONE }
		add(progress, 24)
		message = text(notice ?: "").apply { gravity = Gravity.CENTER_HORIZONTAL }
		add(message)
		cancel = button(R.string.orbit_cancel) { running?.cancel() }.apply { visibility = View.GONE }
		actions -= cancel
		add(cancel)
	}

	/** Runs action off the main thread, then done with its result on it */
	private fun <T> run(action: (OrbitFlow) -> T, done: (T) -> Unit)
	{
		if(running != null)
			return
		val flow = OrbitFlow(store, store::engine, { step -> runOnUiThread { if(running != null) message.setText(stepText(step)) } })
		running = flow
		actions.forEach { it.isEnabled = false }
		progress.visibility = View.VISIBLE
		cancel.visibility = View.VISIBLE
		message.text = ""
		window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
		Thread({
			var error: String? = null
			val result = try
			{
				action(flow)
			}
			catch(e: OrbitException)
			{
				Log.w(TAG, "Failed: ${e.code}")
				error = e.code
				null
			}
			catch(e: RuntimeException)
			{
				Log.e(TAG, "Failed", e)
				error = e.javaClass.simpleName
				null
			}
			runOnUiThread {
				running = null
				if(isDestroyed)
					return@runOnUiThread
				window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
				actions.forEach { it.isEnabled = true }
				progress.visibility = View.GONE
				cancel.visibility = View.GONE
				message.text = error?.let { errorText(it) } ?: ""
				if(error == null)
					@Suppress("UNCHECKED_CAST") done(result as T)
			}
		}, "Orbit").start()
	}

	private fun pair(host: String, code: String) = run({ flow ->
		flow.trust(host, code)
		val registered = flow.pair { address, pin, account -> register(address, pin, account) }
		getDatabase(this).saveRegisteredHost(RegisteredHost(registered), null)
		store.mac = MacAddress(registered.serverMac).value
	}) {
		pairing = false
		show()
	}

	/** The console's own Remote Play registration, by Chiaki. Blocks. */
	private fun register(address: String, pin: String, account: String): RegistHost
	{
		val events = ArrayBlockingQueue<RegistEvent>(1)
		val log = ChiakiLog(ChiakiLog.Level.ERROR.value) { _, text -> Log.e(TAG, text) }
		val regist = try
		{
			Regist(RegistInfo(Target.PS5_1, address, false, null, Base64.decode(account, Base64.DEFAULT), pin.toInt()), log) { events.offer(it) }
		}
		catch(e: CreateError)
		{
			throw OrbitException("register")
		}
		try
		{
			return when(val event = events.poll(REGISTER_TIMEOUT_S, TimeUnit.SECONDS))
			{
				is RegistEventSuccess -> event.host
				null -> throw OrbitException("native_timeout")
				else -> throw OrbitException("register")
			}
		}
		finally
		{
			regist.stop()
			regist.dispose()
		}
	}

	private fun setAway(on: Boolean) = run({ flow -> if(on) flow.enableAway() else flow.disableAway() }) {
		show(if(on) getString(R.string.orbit_away_done) else null)
	}

	private fun play() = run({ flow ->
		val route = flow.connect()
		val mac = MacAddress(store.mac)
		val registered = getDatabase(this).registeredHostDao().getByMac(mac).blockingGet() ?: throw OrbitException("not_paired")
		val preferences = Preferences(this)
		ConnectInfo(true, route.address, registered.rpRegistKey, registered.rpKey,
			preferences.videoProfile(mac, true, away = route.away),
			enableDualSense = preferences.dualSenseEnabled, orbit = true)
	}) { connectInfo ->
		// In a task of its own, as MainActivity starts it
		startActivity(Intent(this, StreamActivity::class.java)
			.putExtra(StreamActivity.EXTRA_CONNECT_INFO, connectInfo)
			.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
	}

	private fun stepText(step: OrbitStep) = when(step)
	{
		OrbitStep.FINDING -> R.string.orbit_step_finding
		OrbitStep.TRUSTING -> R.string.orbit_step_trusting
		OrbitStep.PREPARING -> R.string.orbit_step_preparing
		OrbitStep.REGISTERING -> R.string.orbit_step_registering
		OrbitStep.LINK_PS5 -> R.string.orbit_step_link_ps5
		OrbitStep.LINK_PHONE -> R.string.orbit_step_link_phone
		OrbitStep.AWAY_SEARCHING -> R.string.orbit_step_away_searching
		OrbitStep.AWAY_CONNECTING -> R.string.orbit_step_away_connecting
	}

	private fun errorText(code: String): String = when(code)
	{
		"cancelled" -> ""
		"unreachable" -> getString(R.string.orbit_error_unreachable)
		"protocol" -> getString(R.string.orbit_error_protocol)
		"address" -> getString(R.string.orbit_error_address)
		"code" -> getString(R.string.orbit_error_code)
		"rate_limit" -> getString(R.string.orbit_error_rate_limit)
		"locked", "not_paired", "state" -> getString(R.string.orbit_error_locked)
		"inactive" -> getString(R.string.orbit_error_inactive)
		"activation_required", "remote_play_disabled", "recovery_required" -> getString(R.string.orbit_error_account)
		"user_changed", "session_expired" -> getString(R.string.orbit_error_user_changed)
		"busy", "streaming" -> getString(R.string.orbit_error_busy)
		"register" -> getString(R.string.orbit_error_register)
		"expired", "native_timeout" -> getString(R.string.orbit_error_timeout)
		"link_refused", "link_join", "link_busy", "link_unavailable" -> getString(R.string.orbit_error_link_setup)
		"link_removed" -> getString(R.string.orbit_error_link_removed)
		"away_offline" -> getString(R.string.orbit_error_away_offline)
		"away_blocked" -> getString(R.string.orbit_error_away_blocked)
		"away_unreachable" -> getString(R.string.orbit_error_away_unreachable)
		"link_ports" -> getString(R.string.orbit_error_link_ports)
		"link_failed" -> getString(R.string.orbit_error_link_failed)
		else -> getString(R.string.orbit_error_other, code)
	}
}
