// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import com.metallic.chiaki.lib.ControllerState
import kotlin.math.hypot
import kotlin.math.min

/** A controller on the screen: every finger holds what it touches, and a stick follows its finger */
class PadView(context: Context, private val changed: (ControllerState) -> Unit): View(context)
{
	private class Key(val button: UInt, val label: String, val trigger: Int = 0)
	{
		val box = RectF()
		var held = false
	}

	private class Stick
	{
		var x = 0f; var y = 0f
		var pointer = -1
		var dx = 0f; var dy = 0f
	}

	private val up = Key(ControllerState.BUTTON_DPAD_UP, "▲"); private val down = Key(ControllerState.BUTTON_DPAD_DOWN, "▼")
	private val left = Key(ControllerState.BUTTON_DPAD_LEFT, "◀"); private val right = Key(ControllerState.BUTTON_DPAD_RIGHT, "▶")
	private val cross = Key(ControllerState.BUTTON_CROSS, "✕"); private val circle = Key(ControllerState.BUTTON_MOON, "○")
	private val square = Key(ControllerState.BUTTON_BOX, "□"); private val triangle = Key(ControllerState.BUTTON_PYRAMID, "△")
	private val l1 = Key(ControllerState.BUTTON_L1, "L1"); private val r1 = Key(ControllerState.BUTTON_R1, "R1")
	private val l2 = Key(0U, "L2", 1); private val r2 = Key(0U, "R2", 2)
	private val l3 = Key(ControllerState.BUTTON_L3, "L3"); private val r3 = Key(ControllerState.BUTTON_R3, "R3")
	private val create = Key(ControllerState.BUTTON_SHARE, "Create"); private val options = Key(ControllerState.BUTTON_OPTIONS, "Options")
	private val ps = Key(ControllerState.BUTTON_PS, "PS")
	private val keys = listOf(up, down, left, right, cross, circle, square, triangle, l1, r1, l2, r2, l3, r3, create, options, ps)
	private val sticks = listOf(Stick(), Stick())
	private val fingers = mutableMapOf<Int, Key>()
	private var reach = 1f

	private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
	private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; color = Color.argb(70, 255, 255, 255) }
	private val words = Paint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.CENTER; color = Color.WHITE }

	override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int)
	{
		// In units of the shorter side, from the bottom corners, where the thumbs are
		val u = min(w / 2.05f, h.toFloat()) / 100f
		val width = w.toFloat(); val height = h.toFloat()
		fun round(key: Key, x: Float, y: Float, radius: Float) = key.box.set(x - radius, y - radius, x + radius, y + radius)
		fun wide(key: Key, x: Float, y: Float, half: Float, tall: Float) = key.box.set(x - half, y - tall, x + half, y + tall)
		reach = 13f * u
		for((side, key) in listOf(-1f to listOf(l2, l1, l3), 1f to listOf(r2, r1, r3)))
		{
			val edge = if(side < 0) 0f else width
			wide(key[0], edge - side * 18 * u, height - 88 * u, 14 * u, 6.5f * u)
			wide(key[1], edge - side * 50 * u, height - 88 * u, 14 * u, 6.5f * u)
			round(key[2], edge - side * 85 * u, height - 38 * u, 6 * u)
		}
		listOf(up to (0f to -13f), down to (0f to 13f), left to (-13f to 0f), right to (13f to 0f)).forEach { (key, at) ->
			round(key, 26 * u + at.first * u, height - 56 * u + at.second * u, 8.4f * u) }
		listOf(triangle to (0f to -13f), cross to (0f to 13f), square to (-13f to 0f), circle to (13f to 0f)).forEach { (key, at) ->
			round(key, width - 26 * u + at.first * u, height - 56 * u + at.second * u, 8.4f * u) }
		sticks[0].x = 62 * u; sticks[0].y = height - 22 * u
		sticks[1].x = width - 62 * u; sticks[1].y = height - 22 * u
		wide(create, width / 2 - 20 * u, height - 10 * u, 11 * u, 5 * u)
		wide(options, width / 2 + 20 * u, height - 10 * u, 11 * u, 5 * u)
		round(ps, width / 2, height - 10 * u, 7 * u)
		line.strokeWidth = .5f * u
	}

	private fun state() = ControllerState().also { state ->
		keys.filter { it.held }.forEach {
			state.buttons = state.buttons or it.button
			if(it.trigger == 1) state.l2State = 255U
			if(it.trigger == 2) state.r2State = 255U
		}
		state.leftX = (sticks[0].dx * Short.MAX_VALUE).toInt().toShort(); state.leftY = (sticks[0].dy * Short.MAX_VALUE).toInt().toShort()
		state.rightX = (sticks[1].dx * Short.MAX_VALUE).toInt().toShort(); state.rightY = (sticks[1].dy * Short.MAX_VALUE).toInt().toShort()
	}

	private fun update()
	{
		keys.forEach { key -> key.held = fingers.values.contains(key) }
		changed(state())
		invalidate()
	}

	/** The key under a finger, a little beyond its edge too: thumbs are not precise */
	private fun keyAt(x: Float, y: Float) = keys.map { it to hypot(maxOf(it.box.left - x, 0f, x - it.box.right), maxOf(it.box.top - y, 0f, y - it.box.bottom)) }
		.filter { it.second < reach * .35f }.minByOrNull { it.second }?.first

	private fun drag(stick: Stick, x: Float, y: Float)
	{
		val dx = (x - stick.x) / reach; val dy = (y - stick.y) / reach
		val far = maxOf(1f, hypot(dx, dy))
		stick.dx = dx / far; stick.dy = dy / far
	}

	@Suppress("ClickableViewAccessibility")
	override fun onTouchEvent(event: MotionEvent): Boolean
	{
		val index = event.actionIndex
		val id = event.getPointerId(index)
		when(event.actionMasked)
		{
			MotionEvent.ACTION_DOWN, MotionEvent.ACTION_POINTER_DOWN -> {
				val x = event.getX(index); val y = event.getY(index)
				val stick = sticks.firstOrNull { it.pointer < 0 && hypot(x - it.x, y - it.y) < reach * 1.5f }
				val key = keyAt(x, y)
				if(key != null)
				{
					fingers[id] = key
					performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
				}
				else if(stick != null)
				{
					stick.pointer = id
					drag(stick, x, y)
				}
			}
			MotionEvent.ACTION_MOVE -> for(i in 0 until event.pointerCount)
			{
				val pointer = event.getPointerId(i)
				val stick = sticks.firstOrNull { it.pointer == pointer }
				if(stick != null)
					drag(stick, event.getX(i), event.getY(i))
				else if(fingers.containsKey(pointer))
					// A thumb sliding over the D-pad goes from one direction to the next
					keyAt(event.getX(i), event.getY(i))?.let { fingers[pointer] = it }
			}
			MotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP -> {
				fingers.remove(id)
				sticks.firstOrNull { it.pointer == id }?.let { it.pointer = -1; it.dx = 0f; it.dy = 0f }
			}
			MotionEvent.ACTION_CANCEL -> release()
		}
		update()
		return true
	}

	fun release()
	{
		fingers.clear()
		sticks.forEach { it.pointer = -1; it.dx = 0f; it.dy = 0f }
		update()
	}

	override fun onDraw(canvas: Canvas)
	{
		super.onDraw(canvas)
		for(key in keys)
		{
			val radius = min(key.box.width(), key.box.height()) / 2
			fill.color = if(key.held) Color.rgb(135, 59, 255) else if(key === ps) Color.argb(150, 135, 59, 255) else Color.argb(38, 255, 255, 255)
			canvas.drawRoundRect(key.box, radius, radius, fill)
			canvas.drawRoundRect(key.box, radius, radius, line)
			words.textSize = if(key.label.length > 2) radius * .72f else radius * .85f
			canvas.drawText(key.label, key.box.centerX(), key.box.centerY() + words.textSize * .36f, words)
		}
		for(stick in sticks)
		{
			fill.color = Color.argb(26, 255, 255, 255)
			canvas.drawCircle(stick.x, stick.y, reach * 1.15f, fill)
			canvas.drawCircle(stick.x, stick.y, reach * 1.15f, line)
			fill.color = if(stick.pointer >= 0) Color.rgb(135, 59, 255) else Color.argb(90, 255, 255, 255)
			canvas.drawCircle(stick.x + stick.dx * reach * .6f, stick.y + stick.dy * reach * .6f, reach * .62f, fill)
		}
	}
}
